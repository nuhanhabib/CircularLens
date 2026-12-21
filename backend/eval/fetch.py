"""Download the evaluation documents and verify them.

    python -m eval.fetch [--dest eval/documents]

Each file is checked against the SHA-256 in documents.json, so every run evaluates
exactly the same bytes. Files already present and matching are skipped.
"""

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
MANIFEST = EVAL_DIR / "documents.json"
USER_AGENT = "Mozilla/5.0 (compatible; CircularLens-eval/1.0)"
MAX_BYTES = 20 * 1024 * 1024


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(url: str) -> bytes:
    if not url.startswith("https://"):
        raise ValueError("only https URLs are fetched")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        data: bytes = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("file larger than expected")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.fetch")
    parser.add_argument("--dest", type=Path, default=EVAL_DIR / "documents")
    args = parser.parse_args()
    args.dest.mkdir(parents=True, exist_ok=True)

    failures = 0
    for doc in json.loads(MANIFEST.read_text())["documents"]:
        target = args.dest / doc["file"]
        if target.exists() and sha256(target) == doc["sha256"]:
            print(f"ok       {doc['file']}")
            continue
        try:
            data = fetch(doc["url"])
        except Exception as exc:
            print(f"failed   {doc['file']}: {exc}", file=sys.stderr)
            failures += 1
            continue
        if hashlib.sha256(data).hexdigest() != doc["sha256"]:
            # The publisher may have replaced the file, or served an error page.
            print(f"mismatch {doc['file']}: checksum differs; not saved", file=sys.stderr)
            failures += 1
            continue
        target.write_bytes(data)
        print(f"fetched  {doc['file']}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
