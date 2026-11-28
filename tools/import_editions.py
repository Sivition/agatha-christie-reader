#!/usr/bin/env python3
"""Import only catalogued FB2/EPUB editions from the owner's Telegram Desktop JSON export.
Dry run by default. No network, credentials, uploads or commits.
"""
import argparse, hashlib, json, re, shutil, tempfile, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

MAX = 32 * 1024 * 1024
CHANNEL_IDS = {2216286519, -2216286519, -1002216286519}
URL = re.compile(r"https://t\.me/books_AgKr/([1-9]\d*)", re.I)
FMT = re.compile(r"\.(fb2|epub)\b", re.I)

def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as t:
        temp = Path(t.name)
        json.dump(data, t, ensure_ascii=False, indent=2)
        t.write("\n")
    temp.replace(path)

def messages(data):
    candidates = [data]
    if isinstance(data.get("chats"), dict):
        candidates += data["chats"].get("list", [])
    matches = []
    for c in candidates:
        try:
            if int(c.get("id", 0)) in CHANNEL_IDS and isinstance(c.get("messages"), list):
                matches.append(c)
        except (ValueError, TypeError):
            continue
    if len(matches) != 1:
        raise ValueError("Expected exactly one export of channel books_AgKr (ID 2216286519)")
    return matches[0]["messages"]

def expected(catalog):
    result = {}
    for book in catalog:
        for f in book.get("telegramFiles", []):
            url, fmt = URL.fullmatch(f.get("url", "")), FMT.search(f.get("title", ""))
            if not url or not fmt:
                continue
            mid = int(url[1])
            if mid in result:
                raise ValueError(f"Duplicate catalog message ID {mid}")
            result[mid] = (fmt[1].lower(), f["title"])
    return result

def safe_xml(data):
    # Reject DTD/entity declarations even in UTF-16 encoded source.
    if re.search(br"<!\s*(DOCTYPE|ENTITY)", data.replace(b"\0", b""), re.I):
        raise ValueError("DTD or entity declaration is not supported")
    return ET.fromstring(data)

def validate(path, fmt):
    if not 0 < path.stat().st_size <= MAX:
        raise ValueError("Empty file or exceeds 32 MiB")
    if fmt == "fb2":
        root = safe_xml(path.read_bytes())
        if root.tag.split("}")[-1] != "FictionBook":
            raise ValueError("Not a FictionBook document")
        if not any(n.tag.split("}")[-1] == "p" and "".join(n.itertext()).strip()
                   for body in root if body.tag.split("}")[-1] == "body" for n in body.iter()):
            raise ValueError("No readable FB2 body")
    else:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            if len(infos) > 10000 or len({i.filename for i in infos}) != len(infos):
                raise ValueError("Invalid EPUB directory")
            if any(i.file_size > MAX or i.flag_bits & 1 for i in infos):
                raise ValueError("Oversized or encrypted EPUB entry")
            if sum(i.file_size for i in infos) > 128*1024*1024:
                raise ValueError("Oversized expanded EPUB archive")
            if z.getinfo("mimetype").file_size != 20 or z.read("mimetype") != b"application/epub+zip":
                raise ValueError("Not an EPUB document")
            root = safe_xml(z.read("META-INF/container.xml"))
            package = root.find(".//{*}rootfile")
            if package is None:
                raise ValueError("EPUB has no package")
            opf = safe_xml(z.read(package.attrib["full-path"]))
            if not opf.findall(".//{*}spine/{*}itemref"):
                raise ValueError("EPUB has no reading order")

def prepare(export, repo):
    targets = expected(load(repo / "data/catalog.json"))
    found, errors = {}, {}
    root = export.parent.resolve()
    for m in messages(load(export)):
        try:
            mid = int(m.get("id", 0))
        except (ValueError, TypeError):
            continue
        if mid not in targets:
            continue
        if mid in found:
            errors[mid] = "Duplicate exported message ID"
            continue
        raw = m.get("file")
        if not isinstance(raw, str):
            errors[mid] = "Attachment missing from export"
            continue
        source = (root / raw).resolve()
        fmt, title = targets[mid]
        try:
            if not source.is_relative_to(root) or not source.is_file():
                raise ValueError("Attachment missing or outside export folder")
            if source.suffix.lower() != "."+fmt:
                raise ValueError("File extension differs from catalog")
            validate(source, fmt)
            found[mid] = (source, fmt, title)
        except (ValueError, OSError, ET.ParseError, KeyError, zipfile.BadZipFile) as e:
            errors[mid] = str(e)
    for mid in targets:
        if mid not in found:
            errors.setdefault(mid, "Message or attachment absent from export")
    for mid in errors:
        found.pop(mid, None)
    return targets, found, errors

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("export", type=Path, help="Telegram Desktop result.json (with files)")
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--apply", action="store_true", help="Copy approved files into the LOCAL repository")
    p.add_argument("--allow-partial", action="store_true", help="Allow incomplete export on apply")
    p.add_argument("--rights-note", default="", help="Public, non-secret basis for owner's authorization to redistribute every selected edition on the public site")
    p.add_argument("--report", type=Path, help="Optional local JSON report path outside the public repository")
    args = p.parse_args()
    targets, found, errors = prepare(args.export.resolve(), args.repo.resolve())
    print(f"Catalog editions: {len(targets)}; validated: {len(found)}; missing/invalid: {len(errors)}")
    for mid, error in sorted(errors.items()):
        print(f"{mid}: {error}")
    if args.report:
        if args.report.resolve().is_relative_to(args.repo.resolve()):
            p.error("Report must be outside public repository")
        atomic_json(args.report, {"expected":len(targets),"validated":sorted(found),"missing":errors})
    if not args.apply:
        print("Dry run only. No files copied. No publication.")
        return
    if not args.rights_note.strip():
        p.error("--apply requires --rights-note confirming authorization for PUBLIC redistribution")
    if errors and not args.allow_partial:
        p.error("Export incomplete; resolve missing editions or explicitly use --allow-partial")
    dest = args.repo.resolve() / "data/editions"
    dest.mkdir(parents=True, exist_ok=True)
    manifest_path = dest / "index.json"
    manifest = load(manifest_path) if manifest_path.exists() else {}
    # Preflight all replacements: never silently replace an existing edition.
    for mid, (source, fmt, title) in found.items():
        out = dest / f"{mid}.{fmt}"
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if out.exists() and hashlib.sha256(out.read_bytes()).hexdigest() != digest:
            p.error(f"Existing edition {mid} differs; review manually")
    for mid, (source, fmt, title) in sorted(found.items()):
        out = dest / f"{mid}.{fmt}"
        if not out.exists():
            shutil.copyfile(source, out)
        manifest[str(mid)] = {
            "file": f"data/editions/{mid}.{fmt}", "format": fmt,
            "rights": "owner-authorized", "source": args.rights_note.strip(),
            "telegram": f"https://t.me/books_AgKr/{mid}",
            "sha256": hashlib.sha256(out.read_bytes()).hexdigest()
        }
    atomic_json(manifest_path, manifest)
    print(f"Local repository updated: {len(found)} editions. Review rights, report, size and diff before publishing.")
if __name__ == "__main__":
    main()
