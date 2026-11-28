#!/usr/bin/env python3
"""Restore only already approved, indexed files from the original local downloads."""
import shutil
import sys
from pathlib import Path
from import_editions import load, validate, expected
from sync_channel import ROOT, STATE, digest, git, REMOTE

def main():
    if len(sys.argv) != 2:
        raise SystemExit("Supply original download directory")
    folder = Path(sys.argv[1]).resolve(strict=True)
    if git("remote", "get-url", "origin", capture=True) != REMOTE:
        raise RuntimeError("Unexpected remote")
    if git("branch", "--show-current", capture=True) != "main":
        raise RuntimeError("Expected main branch")
    if git("rev-list", "--count", "origin/main..HEAD", capture=True) != "0":
        raise RuntimeError("Unpublished local commit; review first")
    if git("diff", "--cached", "--name-only", capture=True):
        raise RuntimeError("Staged changes already exist")
    manifest = load(ROOT/"data/editions/index.json")
    report = load(STATE/"offline-import-report.json")
    targets = expected(load(ROOT/"data/catalog.json"))
    ready = {}
    for mid, entry in manifest.items():
        fmt = targets[int(mid)][0]
        rel = f"data/editions/{mid}.{fmt}"
        if entry["file"] != rel or entry["rights"] != "owner-authorized":
            raise RuntimeError(f"Unapproved or inconsistent manifest entry {mid}")
        match = report["matches"][mid]
        source = (folder/match["file"]).resolve(strict=True)
        if not source.is_relative_to(folder) or digest(source) != entry["sha256"]:
            raise RuntimeError(f"Original file differs from approved hash: {mid}")
        validate(source, fmt)
        attr = git("check-attr", "text", "--", rel, capture=True)
        if not attr.endswith(": text: unset"):
            raise RuntimeError(f"Byte-preserving attribute missing: {mid}")
        ready[rel] = source
    dirty = set(git("diff", "--name-only", capture=True).splitlines())
    if not dirty.issubset(ready):
        raise RuntimeError("Unrelated modifications present")
    for rel, source in ready.items():
        dest = ROOT/rel
        if not dest.is_file() or dest.is_symlink():
            raise RuntimeError(f"Unexpected destination: {rel}")
    for rel, source in ready.items():
        dest = ROOT/rel
        if digest(dest) != digest(source):
            shutil.copyfile(source, dest)
    git("add", "--", *ready)
    staged = set(git("diff", "--cached", "--name-only", capture=True).splitlines())
    if not staged.issubset(ready):
        raise RuntimeError("Unexpected staged files")
    # Verify index blob bytes by comparing their Git blob IDs to the originals,
    # using --no-filters so newline conversion cannot mask a difference.
    for rel, source in ready.items():
        expected_blob = git("hash-object", "--no-filters", str(source), capture=True)
        actual_blob = git("rev-parse", ":"+rel, capture=True)
        if actual_blob != expected_blob:
            raise RuntimeError(f"Staged original-byte check failed: {rel}")
    print(f"Verified original bytes in Git index: {len(ready)}", flush=True)
    if not staged:
        print("No changes necessary")
        return
    git("-c", "user.name=Reading Room Sync", "-c",
        "user.email=reading-room-sync@users.noreply.github.com",
        "commit", "-m", "Restore original bytes of approved editions")
    git("push", "origin", "main", interactive=True)
    print(f"Restored and pushed {len(staged)} changed files; all {len(ready)} index entries verified")
if __name__ == "__main__":
    main()
