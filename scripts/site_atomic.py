"""Stage optional writes outside both the archive and the public bundle.

A hosted runner can be stopped between any two writes. No staging file should
be part of a later upload even if the process never reaches its finally block.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory


def write(path, payload, *, root, compact=False):
    path, root = Path(path).absolute(), Path(root).absolute()
    if (not path.is_relative_to(root) or path.is_symlink() or path.suffix!=".json"
            or root.is_symlink() or any(p.is_symlink() for p in path.parents if p.is_relative_to(root))):
        raise ValueError("Unexpected optional output")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Public files can be nested under Vite's public/ directory.
    stage = root.parent.parent if root.parent.name=="public" else root.parent
    with TemporaryDirectory(dir=stage,prefix=".site-write-") as scratch:
        pending = Path(scratch)/"new"
        with pending.open("x",encoding="utf-8") as stream:
            json.dump(payload,stream,ensure_ascii=False,allow_nan=False,
                      separators=(",",":") if compact else None)
        pending.replace(path)
