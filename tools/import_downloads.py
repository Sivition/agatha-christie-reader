#!/usr/bin/env python3
"""Offline import of original channel downloads; no Telegram API required."""
import argparse
import collections
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path
from import_editions import expected, validate, load, atomic_json
from sync_channel import ROOT, STATE, LIMIT, digest, check_repo, git

def normalize(name):
    return unicodedata.normalize("NFC", re.sub(r"[\s_]+", " ", name.strip())).casefold()

def scan(folder, targets):
    by_name = collections.defaultdict(list)
    names = {}
    for mid, (fmt, title) in targets.items():
        name = re.sub(r" · №\d+$", "", title)
        names[mid] = name
        by_name[normalize(name)].append(mid)
    candidates = collections.defaultdict(list)
    unknown, invalid, collisions = [], {}, {}
    total = 0
    for p in sorted(folder.rglob("*")):
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(folder):
            continue
        if p.suffix.lower() not in {".fb2", ".epub"}:
            continue
        total += 1
        rel = p.relative_to(folder).as_posix()
        key = normalize(p.name)
        mids = by_name.get(key, [])
        # Chrome adds " (1)" or "(1)" before the extension. Never
        # strip it if the full original filename matches a catalog entry.
        if not mids:
            key2 = re.sub(r"\s*\([1-9]\d*\)(?=\.(fb2|epub)$)", "", key)
            mids = by_name.get(key2, [])
        if not mids:
            unknown.append(rel)
            continue
        try:
            validate(p, targets[mids[0]][0])
            sha = digest(p)
        except Exception as exc:
            invalid[rel] = f"{p.stat().st_size} bytes; " + type(exc).__name__ + ": " + str(exc)
            continue
        if len(mids) != 1:
            collisions[rel] = {"ids":mids, "sha256":sha}
            continue
        candidates[mids[0]].append((p, sha))
    matched, duplicates, conflicts = {}, {}, {}
    for mid, items in candidates.items():
        if len({sha for _, sha in items}) != 1:
            conflicts[str(mid)] = [p.relative_to(folder).as_posix() for p, _ in items]
            continue
        p, sha = items[0]
        matched[mid] = (p, sha)
        if len(items) > 1:
            duplicates[str(mid)] = [p.relative_to(folder).as_posix() for p, _ in items]
    # Identical local copies can serve both same-name catalog entries, but
    # record the inference rather than claiming exact Telegram provenance.
    resolved_identical = {}
    groups = collections.defaultdict(list)
    for rel, info in collisions.items():
        groups[tuple(info["ids"])].append((rel, info["sha256"]))
    for ids, items in groups.items():
        if len(items) != len(ids) or len({sha for _, sha in items}) != 1:
            continue
        for mid, (rel, sha) in zip(sorted(ids), sorted(items)):
            matched[mid] = (folder / rel, sha)
            resolved_identical[str(mid)] = {"file":rel, "sha256":sha, "candidate_ids":list(ids)}
            del collisions[rel]
    report = {
        "catalog_editions": len(targets), "downloaded_files": total,
        "matched": len(matched),
        "matches": {str(mid): {"file":p.relative_to(folder).as_posix(),"sha256":sha}
                    for mid,(p,sha) in sorted(matched.items())},
        "missing_or_unresolved": {str(mid):names[mid] for mid in sorted(set(targets)-set(matched))},
        "same_name_multiple_message_ids": collisions,
        "identical_same_name_inference": resolved_identical,
        "different_content_same_name": conflicts,
        "identical_local_duplicates": duplicates,
        "unmatched_files": unknown, "invalid_files": invalid
    }
    return matched, report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    folder = args.folder.resolve(strict=True)
    if not folder.is_dir() or folder.is_relative_to(ROOT.resolve()):
        parser.error("Use a download directory outside the repository")
    targets = expected(load(ROOT / "data/catalog.json"))
    if args.publish:
        check_repo()
        targets = expected(load(ROOT / "data/catalog.json"))
    matched, report = scan(folder, targets)
    STATE.mkdir(parents=True, exist_ok=True)
    report_path = STATE / "offline-import-report.json"
    atomic_json(report_path, report)
    print("Catalog editions:", report["catalog_editions"])
    print("Downloaded FB2/EPUB:", report["downloaded_files"])
    print("Matched editions:", report["matched"])
    print("Identical same-name inferred matches:", len(report["identical_same_name_inference"]))
    print("Missing/unresolved:", len(report["missing_or_unresolved"]))
    print("Ambiguous names:", len(report["same_name_multiple_message_ids"]))
    print("Conflicting local files:", len(report["different_content_same_name"]))
    print("Unmatched files:", len(report["unmatched_files"]))
    print("Invalid files:", len(report["invalid_files"]))
    print("Identical duplicate groups:", len(report["identical_local_duplicates"]))
    print("Report:", report_path)
    for mid, name in report["missing_or_unresolved"].items():
        print("UNRESOLVED", mid, name)
    for name in report["unmatched_files"]:
        print("UNMATCHED", name)
    for name, info in report["same_name_multiple_message_ids"].items():
        print("AMBIGUOUS", name, "IDs:", info["ids"], "SHA256:", info["sha256"])
    for name, error in report["invalid_files"].items():
        print("INVALID", name, error)
    for mid, names in report["different_content_same_name"].items():
        print("CONFLICT", mid, names)
    if not args.publish:
        print("Dry run: no repository files changed.")
        return
    if not matched:
        parser.error("No unambiguous matches")
    print("Unique filename matches and byte-identical same-name groups will be considered.")
    print("Filenames do not independently prove Telegram message provenance.")
    print("Public GitHub Pages files can be downloaded by everyone.")
    if input("Confirm public redistribution rights for these editions; type PUBLIC: ").strip() != "PUBLIC":
        return
    if report["missing_or_unresolved"]:
        if input("Import partial catalog, leaving unresolved links untouched? Type PARTIAL: ").strip() != "PARTIAL":
            return
    dest = ROOT / "data/editions"
    index = dest / "index.json"
    manifest = load(index) if index.exists() else {}
    ready = {}
    for mid, (source, sha) in matched.items():
        fmt = targets[mid][0]
        out = dest / f"{mid}.{fmt}"
        old = manifest.get(str(mid))
        if old or out.exists():
            if (not old or old.get("file") != out.relative_to(ROOT).as_posix()
                or old.get("sha256") != sha or not out.is_file() or digest(out) != sha):
                raise RuntimeError(f"Existing edition {mid} differs; no files copied")
            continue
        ready[mid] = (source, sha, fmt)
    current = sum(p.stat().st_size for p in ROOT.rglob("*")
                  if p.is_file() and ".git" not in p.relative_to(ROOT).parts)
    if current + sum(p.stat().st_size for p, _, _ in ready.values()) > LIMIT:
        raise RuntimeError("Projected site exceeds 850 MiB; no files copied")
    if not ready:
        print("No changes needed")
        return
    for source, sha, fmt in ready.values():
        validate(source, fmt)
        if digest(source) != sha:
            raise RuntimeError("Source changed during scan; no files copied")
    dest.mkdir(parents=True, exist_ok=True)
    paths = []
    for mid, (source, sha, fmt) in sorted(ready.items()):
        out = dest / f"{mid}.{fmt}"
        shutil.copyfile(source, out)
        if digest(out) != sha:
            raise RuntimeError("Copy verification failed")
        rel = out.relative_to(ROOT).as_posix()
        paths.append(rel)
        manifest[str(mid)] = {"file":rel, "format":fmt, "rights":"owner-authorized",
                              "source":("Owner-supplied identical same-name copies; exact message provenance inferred; explicit public redistribution approval" if str(mid) in report["identical_same_name_inference"] else "Owner-supplied original download, filename match and explicit public redistribution approval"),
                              "telegram":f"https://t.me/books_AgKr/{mid}", "sha256":sha}
    atomic_json(index, manifest)
    paths.append(index.relative_to(ROOT).as_posix())
    git("add", "--", *paths)
    if set(git("diff", "--cached", "--name-only", capture=True).splitlines()) != set(paths):
        raise RuntimeError("Unexpected staged files; no commit")
    git("-c", "user.name=Reading Room Sync", "-c",
        "user.email=reading-room-sync@users.noreply.github.com",
        "commit", "-m", f"Import {len(ready)} approved local editions")
    git("push", "origin", "main", interactive=True)
    print(f"Pushed {len(ready)} approved editions. Pages deployment still needs verification.")

if __name__ == "__main__":
    main()
