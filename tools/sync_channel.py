#!/usr/bin/env python3
"""Local owner-operated reading-room synchronization. Never commit secrets.

Run from a dedicated checkout. State is stored under LOCALAPPDATA, not Git.
setup = local interactive Telegram authorization; run = private download only;
approve = explicitly authorize current catalog editions for public redistribution;
run --publish = download and publish ONLY approved exact message IDs.
"""
import argparse
import asyncio
import getpass
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from import_editions import expected, validate, atomic_json, load, MAX

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ReadingRoomSync" / "books_AgKr"
CONFIG = STATE / "config.json"
CACHE = STATE / "cache"
REMOTE = "https://github.com/Sivition/agatha-christie-reader.git"
CHANNEL = "books_AgKr"
CHANNEL_ID = 2216286519
LIMIT = 850 * 1024 * 1024
LOG = logging.getLogger("reading-room")

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def git(*args, capture=False, interactive=False):
    env = os.environ.copy()
    if not interactive:
        env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never")
    p = subprocess.run(["git", "-C", str(ROOT), *args], env=env, check=True,
                       stdout=subprocess.PIPE if capture else None,
                       text=True, encoding="utf-8", errors="replace")
    return p.stdout.strip() if capture else None

def check_repo():
    if STATE.resolve().is_relative_to(ROOT.resolve()):
        raise RuntimeError("Private state must be outside the repository")
    remote = git("remote", "get-url", "origin", capture=True)
    if remote.rstrip("/") not in {REMOTE, REMOTE.removesuffix(".git")}:
        raise RuntimeError("Unexpected Git remote")
    if git("branch", "--show-current", capture=True) != "main":
        raise RuntimeError("Dedicated checkout must be on main")
    if git("status", "--porcelain", capture=True):
        raise RuntimeError("Checkout is not clean. Review git status; no files were reset.")
    git("pull", "--ff-only", "origin", "main")
    if git("rev-list", "--count", "origin/main..HEAD", capture=True) != "0":
        raise RuntimeError("Unpublished local commit exists. Review before pushing manually.")

def save_private(path, data):
    if path.resolve().is_relative_to(ROOT.resolve()):
        raise RuntimeError("Refusing to store private state in Git")
    atomic_json(path, data)

def config():
    if not CONFIG.exists():
        raise RuntimeError("Run setup locally first.")
    return load(CONFIG)

async def setup():
    from telethon import TelegramClient
    api_id = int(input("Telegram api_id: ").strip())
    api_hash = getpass.getpass("Telegram api_hash (hidden): ").strip()
    if api_id <= 0 or not re.fullmatch(r"[a-fA-F0-9]{32}", api_hash):
        raise ValueError("Invalid API credentials format")
    cfg = {"api_id": api_id, "api_hash": api_hash}
    if CONFIG.exists():
        cfg["approved"] = load(CONFIG).get("approved", {})
    client = TelegramClient(str(STATE / "telegram"), api_id, api_hash, receive_updates=False)
    try:
        await client.start(phone=lambda: input("Phone with country code: ").strip(),
                           code_callback=lambda: getpass.getpass("Telegram login code (hidden): "),
                           password=lambda: getpass.getpass("Telegram 2FA password (hidden): "))
        entity = await client.get_entity(CHANNEL)
        if entity.id != CHANNEL_ID:
            raise RuntimeError("Unexpected channel ID")
        save_private(CONFIG, cfg)
        print("Telegram login and channel identity verified. Private state saved.")
    finally:
        await client.disconnect()

def approve():
    check_repo()
    cfg = config()
    targets = expected(load(ROOT / "data/catalog.json"))
    print(f"Current catalog: {len(targets)} FB2/EPUB editions.")
    print("Public redistribution means EVERYONE can access these files on GitHub Pages.")
    print("Approve only editions for which you hold applicable public redistribution rights.")
    print("Enter ALL to approve all current editions, or space-separated message IDs.")
    raw = input("Approved IDs (blank = cancel): ").strip()
    if not raw:
        return
    chosen = set(targets) if raw == "ALL" else {int(x) for x in raw.split()}
    if not chosen or not chosen.issubset(targets):
        raise ValueError("Unknown ID in approval")
    if input("Type PUBLIC to confirm rights and publication: ").strip() != "PUBLIC":
        return
    approved = cfg.setdefault("approved", {})
    for mid in chosen:
        approved[str(mid)] = {"format": targets[mid][0], "title": targets[mid][1]}
    save_private(CONFIG, cfg)
    print(f"Approved {len(chosen)} exact IDs. No books have been published.")

def approved_ids(cfg, targets):
    return {mid for mid, (fmt, title) in targets.items()
            if cfg.get("approved", {}).get(str(mid)) == {"format": fmt, "title": title}}

def verified(path, fmt, sha):
    if not path.is_file() or path.is_symlink() or digest(path) != sha:
        return False
    validate(path, fmt)
    return True

async def run(publish):
    from telethon import TelegramClient, errors
    check_repo()
    cfg = config()
    targets = expected(load(ROOT / "data/catalog.json"))
    approved = approved_ids(cfg, targets)
    dest = ROOT / "data/editions"
    index = dest / "index.json"
    manifest = load(index) if index.exists() else {}
    cache_index = CACHE / "index.json"
    cached = load(cache_index) if cache_index.exists() else {}
    CACHE.mkdir(parents=True, exist_ok=True)
    report = {"catalog": len(targets), "downloaded": [], "cached": [],
              "published_already": [], "errors": {}, "unapproved": sorted(set(targets)-approved)}
    client = TelegramClient(str(STATE / "telegram"), cfg["api_id"], cfg["api_hash"],
                            receive_updates=False, flood_sleep_threshold=60)
    await client.connect()
    ready = {}
    try:
        if not await client.is_user_authorized():
            raise RuntimeError("Telegram session expired. Run setup again locally.")
        entity = await client.get_entity(CHANNEL)
        if entity.id != CHANNEL_ID:
            raise RuntimeError("Unexpected channel ID")
        if getattr(entity, "noforwards", False):
            raise RuntimeError("Channel restricts saving content; no downloads attempted.")
        # Discover only this channel's documents for review. No comments, subscriber data or AI processing.
        queue_path = STATE / "new-editions.json"
        queue = load(queue_path) if queue_path.exists() else {"cursor": 0, "items": {}}
        highest = queue["cursor"]
        async for message in client.iter_messages(entity, min_id=queue["cursor"], reverse=True, wait_time=1):
            highest = max(highest, message.id)
            name = getattr(message.file, "name", "") or ""
            if message.id not in targets and Path(name).suffix.lower() in {".fb2", ".epub"}:
                queue["items"][str(message.id)] = {"name": name, "url": f"https://t.me/{CHANNEL}/{message.id}"}
        queue["cursor"] = highest
        queue["items"] = {k:v for k,v in queue["items"].items() if int(k) not in targets}
        save_private(queue_path, queue)
        report["new_unmapped"] = len(queue["items"])
        # Fetch exact catalog IDs; never infer title-to-file matches.
        ids = sorted(targets)
        for start in range(0, len(ids), 50):
            batch = ids[start:start+50]
            messages = await client.get_messages(entity, ids=batch)
            for mid, message in zip(batch, messages):
                fmt, title = targets[mid]
                try:
                    if not message or message.id != mid or not message.document:
                        raise ValueError("Original attachment unavailable")
                    if getattr(message, "noforwards", False):
                        raise ValueError("Saving restricted")
                    name = getattr(message.file, "name", "") or ""
                    size = message.document.size
                    if Path(name).suffix.lower() != "."+fmt or not 0 < size <= MAX:
                        raise ValueError("Unexpected format or size")
                    doc_id = str(message.document.id)
                    old = manifest.get(str(mid), {})
                    out = dest / f"{mid}.{fmt}"
                    if old:
                        if old.get("file") != f"data/editions/{mid}.{fmt}" or not verified(out, fmt, old.get("sha256")):
                            raise ValueError("Published file does not match manifest")
                        report["published_already"].append(mid)
                        continue
                    target = CACHE / f"{mid}.{fmt}"
                    info = cached.get(str(mid), {})
                    if (info.get("document_id") == doc_id and target.is_file()
                        and target.stat().st_size == size and verified(target, fmt, info.get("sha256"))):
                        report["cached"].append(mid)
                    else:
                        temp = CACHE / f"{mid}.{fmt}.part"
                        try:
                            with temp.open("wb") as stream:
                                await client.download_media(message, file=stream)
                            if temp.stat().st_size != size:
                                raise ValueError("Incomplete download")
                            validate(temp, fmt)
                            temp.replace(target)
                        finally:
                            temp.unlink(missing_ok=True)
                        cached[str(mid)] = {"document_id":doc_id, "sha256":digest(target)}
                        save_private(cache_index, cached)
                        report["downloaded"].append(mid)
                        LOG.info("Validated %s (%s bytes)", mid, size)
                        await asyncio.sleep(0.5)
                    if mid in approved:
                        ready[mid] = (target, fmt, cached[str(mid)]["sha256"])
                except errors.FloodWaitError:
                    raise
                except (ValueError, OSError, KeyError) as exc:
                    report["errors"][str(mid)] = type(exc).__name__ + ": " + str(exc)
                except Exception as exc:
                    report["errors"][str(mid)] = type(exc).__name__
        if publish and ready:
            # Publication is limited to exact explicitly approved IDs. A failed
            # approved download blocks this batch, while unapproved files stay private.
            missing = approved.intersection(int(k) for k in report["errors"])
            if missing:
                raise RuntimeError(f"Approved editions failed validation: {sorted(missing)}")
            current_size = sum(p.stat().st_size for p in ROOT.rglob("*")
                               if p.is_file() and ".git" not in p.relative_to(ROOT).parts)
            if current_size + sum(x[0].stat().st_size for x in ready.values()) > LIMIT:
                raise RuntimeError("Projected site exceeds conservative 850 MiB limit")
            import shutil
            dest.mkdir(parents=True, exist_ok=True)
            paths = []
            for mid, (source, fmt, sha) in ready.items():
                target = dest / f"{mid}.{fmt}"
                if target.exists():
                    raise RuntimeError("Unindexed destination exists; review manually")
                validate(source, fmt)
                if digest(source) != sha:
                    raise RuntimeError("Cached file hash changed")
            for mid, (source, fmt, sha) in sorted(ready.items()):
                target = dest / f"{mid}.{fmt}"
                shutil.copyfile(source, target)
                if digest(target) != sha:
                    raise RuntimeError("Copy verification failed")
                rel = target.relative_to(ROOT).as_posix()
                paths.append(rel)
                manifest[str(mid)] = {"file":rel, "format":fmt, "rights":"owner-authorized",
                                      "source":"Owner explicitly approved public redistribution",
                                      "telegram":f"https://t.me/{CHANNEL}/{mid}", "sha256":sha}
            atomic_json(index, manifest)
            paths.append(index.relative_to(ROOT).as_posix())
            git("add", "--", *paths)
            staged = set(git("diff", "--cached", "--name-only", capture=True).splitlines())
            if staged != set(paths):
                raise RuntimeError("Unexpected staged files; no commit")
            git("-c", "user.name=Reading Room Sync", "-c",
                "user.email=reading-room-sync@users.noreply.github.com",
                "commit", "-m", f"Import {len(ready)} approved editions")
            git("push", "origin", "main")
            report["pushed"] = sorted(ready)
            LOG.info("Pushed %s editions; GitHub Pages deployment is separate", len(ready))
        elif not publish:
            LOG.info("Private synchronization only. No public files changed.")
        elif not approved:
            LOG.info("No approved IDs. Nothing published.")
    finally:
        save_private(STATE / "last-report.json", report)
        await client.disconnect()
        LOG.info("Report: %s", STATE / "last-report.json")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["setup", "approve", "auth-git", "run", "self-test"])
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if args.publish and args.command != "run":
        parser.error("--publish requires run")
    if args.command == "self-test":
        import tempfile
        assert approved_ids({"approved":{"2":{"format":"fb2","title":"A"}}}, {2:("fb2","A"),3:("epub","B")}) == {2}
        assert not approved_ids({"approved":{"2":{"format":"fb2","title":"A"}}}, {2:("fb2","changed")})
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"test.fb2"
            p.write_text("<FictionBook><body><section><p>Test.</p></section></body></FictionBook>", encoding="utf-8")
            validate(p, "fb2")
            assert verified(p, "fb2", digest(p))
            assert not verified(p, "fb2", "0"*64)
        print("PASS: exact-ID approval, changed title gate, FB2 validation and hash verification")
        return
    STATE.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(STATE/"sync.log", encoding="utf-8")])
    # OS releases exclusive lock automatically even after crash. No overlapping runs.
    if os.name == "nt":
        import msvcrt
        lock = (STATE/"sync.lock").open("a+b")
        if lock.tell() == 0:
            lock.write(b"0"); lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            LOG.error("Another synchronization is running")
            return 2
    else:
        import fcntl
        lock = (STATE/"sync.lock").open("a+b")
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    with lock:
        try:
            if args.command == "setup":
                asyncio.run(setup())
            elif args.command == "approve":
                approve()
            elif args.command == "auth-git":
                check_repo()
                git("push", "--dry-run", "origin", "main", interactive=True)
            else:
                asyncio.run(run(args.publish))
        except Exception as exc:
            # Avoid printing credential-bearing exception bodies.
            LOG.error("Stopped: %s", str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
            return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
