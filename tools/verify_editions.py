#!/usr/bin/env python3
"""Check all published files; only IDs and results are printed."""
import collections
import sys
from pathlib import Path
from import_editions import expected, load, validate
from sync_channel import digest

ROOT = Path(__file__).resolve().parents[1]
def main():
    targets = expected(load(ROOT / "data/catalog.json"))
    manifest = load(ROOT / "data/editions/index.json")
    failures = []
    format_counts = collections.Counter()
    paths = set()
    for mid, entry in sorted(manifest.items(), key=lambda x: int(x[0])):
        try:
            fmt = targets[int(mid)][0]
            rel = f"data/editions/{mid}.{fmt}"
            assert entry["format"] == fmt and entry["file"] == rel
            assert entry["rights"] == "owner-authorized"
            assert entry["telegram"].lower() == f"https://t.me/books_AgKr/{mid}".lower()
            path = ROOT / rel
            validate(path, fmt)
            paths.add(rel)
            if digest(path) != entry["sha256"]:
                failures.append((mid, "SHA256 mismatch"))
            format_counts[fmt] += 1
        except Exception as exc:
            failures.append((mid, type(exc).__name__))
    actual = {p.relative_to(ROOT).as_posix() for p in (ROOT/"data/editions").iterdir()
              if p.suffix.lower() in {".fb2", ".epub"}}
    for path in sorted(actual - paths):
        failures.append((path, "unindexed file"))
    print("Manifest:", len(manifest), "Catalog:", len(targets), "Formats:", dict(format_counts))
    print("Missing:", sorted(set(targets)-{int(k) for k in manifest}))
    print("Failures:", len(failures))
    for mid, reason in failures:
        print(mid, reason)
    return int(bool(failures))
if __name__ == "__main__":
    sys.exit(main())
