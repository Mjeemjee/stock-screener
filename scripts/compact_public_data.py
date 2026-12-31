"""Strip JSON whitespace in the built website only, keeping every string and number verbatim."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

from scripts.verify_public_build import PUBLIC_DATA

BOARD = Path(__file__).resolve().parents[1] / "portfolio-board"
TARGETS = tuple(sorted(PUBLIC_DATA & {
    "tracking.json", "screener_results.json", "lab.json", "long_research.json",
    "research.json", "oversold_forward.json", "evolution.json",
}))
# Consume strings (including escaped quotes) verbatim. A full JSON parse must pass first.
TOKEN = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"|[ \t\n\r]+')


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def invalid(_):
    raise ValueError("Non-finite number")


def compact(raw):
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    if not isinstance(value, dict):
        raise ValueError("Expected a public JSON object")
    del value
    result = bytearray()
    previous = 0
    for match in TOKEN.finditer(raw):
        if raw[match.start()] != 34:
            result.extend(raw[previous:match.start()])
            previous = match.end()
    result.extend(raw[previous:])
    return bytes(result)


def process(board=BOARD, *, check=False):
    """Compare every target with the corresponding input before replacing any built file."""
    board = Path(board)
    dist, public = board / "dist", board / "public"
    for path in (board, public, public/"data", dist, dist/"data"):
        if not path.is_dir() or path.is_symlink():
            raise ValueError("Missing or linked website directory")
    if not (dist/"index.html").is_file() or (dist/"index.html").is_symlink():
        raise ValueError("Missing built site")
    if (dist/"data").samefile(public/"data"):
        raise ValueError("The source is not a build output")
    report = {}
    with tempfile.TemporaryDirectory(dir=dist, prefix=".compact-") as folder:
        for name in TARGETS:
            src, target = public/"data"/name, dist/"data"/name
            if src.is_symlink() or target.is_symlink():
                raise ValueError("Linked public data")
            if name not in ("tracking.json", "screener_results.json") and not src.exists() and not target.exists():
                continue
            if not src.is_file() or not target.is_file() or src.samefile(target):
                raise ValueError(f"Missing or overlapping website files: {name}")
            expected = compact(src.read_bytes())
            raw = target.read_bytes()
            if check and raw != expected:
                raise ValueError(f"Compact output differs from source: {name}")
            if raw != expected:
                if compact(raw) != expected:
                    raise ValueError(f"Built data no longer matches source: {name}")
                output = Path(folder)/name
                output.write_bytes(expected)
                shutil.copymode(target, output)
                if compact(output.read_bytes()) != expected:
                    raise ValueError(f"Compact output corrupted: {name}")
            report[name] = dict(before=len(raw), after=len(expected), sha256=hashlib.sha256(expected).hexdigest())
        for name in report:
            pending = Path(folder)/name
            if pending.exists():
                pending.replace(dist/"data"/name)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the existing compact build against public/data")
    records = process(check=parser.parse_args().check)
    print(json.dumps(records, ensure_ascii=False))
    print("Verified compact JSON bytes", sum(v["before"] for v in records.values()),
          "->", sum(v["after"] for v in records.values()))
