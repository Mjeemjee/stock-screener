"""Recover older entries from frozen scans for the individual stock page only.

Keep the existing 100-row recent list. Serve older public fields on demand,
without adding private candidates, holdings or price history to the bundle.
"""
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re

CODE = re.compile(r"(?:HK\.[0-9]{5}|US\.[A-Z0-9][A-Z0-9.\-]{0,29})\Z")
LIMIT = 100
FIELD = "appearance_index"
RANKS = ("original_market_rank", "selection_market_rank", "factor_score")


def _bytes(item):
    return json.dumps(item, ensure_ascii=False, sort_keys=True,
                      allow_nan=False, separators=(",", ":")).encode("utf-8")


def _require(ok):
    if not ok:
        raise ValueError("Invalid candidate history or inconsistent frozen scan")


def _summary(code, older, recent):
    _require(CODE.fullmatch(code) and older and len(recent) == LIMIT)
    raw = _bytes(dict(version=1, code=code, rows=older))
    all_rows = older + recent
    counts = dict(total=len(all_rows), scans=len({r["snapshot_id"] for r in all_rows}),
                  imported=sum(r["provenance"]=="historical_import" for r in all_rows),
                  sha256=hashlib.sha256(raw).hexdigest())
    return counts, raw


def _from_frozen(records, tracking):
    """Compute counts BEFORE display limits. No other hit fields may leave the archive."""
    rows = defaultdict(list)
    for record in records:
        for group in record["payload"]["strategies"]:
            for hit in group["hits"]:
                rows[hit["code"]].append(dict(snapshot_id=record["id"],
                    generated_at=record["payload"]["generated_at"], provenance=record["provenance"],
                    strategy_name=group["meta"]["name"], **{k: hit.get(k) for k in RANKS}))
    recent = tracking["appearances"]
    _require(rows.keys() == recent.keys() == tracking["securities"].keys())
    index, files = {}, {}
    for code, history in rows.items():
        _require(_bytes(history[-LIMIT:]) == _bytes(recent[code]))
        if len(history) > LIMIT:
            index[code], files[code] = _summary(code, history[:-LIMIT], recent[code])
    return dict(version=1, limit=LIMIT, older=index), files


def write(data, records, tracking):
    from scripts.site_atomic import write as _write
    index, files = _from_frozen(records, tracking)
    directory = Path(data)/"appearances"
    _require(not directory.is_symlink())
    for code, raw in files.items():
        # Keep these bytes identical across platforms and package only JSON primitives.
        _write(directory/(code+".json"), json.loads(raw), root=data, compact=True)
    tracking["history_refresh"][FIELD] = index


def check_frozen(records, tracking):
    refresh = tracking.get("history_refresh", {})
    if FIELD not in refresh:
        return  # Published archives before the introduction of the index.
    expected, _ = _from_frozen(records, tracking)
    _require(_bytes(refresh[FIELD]) == _bytes(expected))


def verify_files(data, tracking):
    """Validate the standalone static build even without private snapshot access."""
    folder = Path(data)/"appearances"
    _require(not folder.is_symlink())
    refresh = tracking.get("history_refresh", {})
    if FIELD not in refresh:
        _require(not folder.exists() or not any(folder.iterdir()))
        return
    index = refresh[FIELD]
    _require(type(index) is dict and set(index)=={"version","limit","older"} and
             type(index["version"]) is int and index["version"]==1 and
             type(index["limit"]) is int and index["limit"]==LIMIT and type(index["older"]) is dict)
    expected = index["older"]
    _require(all(CODE.fullmatch(k) for k in expected))
    found = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
    _require(found == {code+".json" for code in expected})
    scans = {a["id"]: (i,a) for i,a in enumerate(tracking["archives"])}
    _require(len(scans)==len(tracking["archives"]))
    for code, published in expected.items():
        path = folder/(code+".json")
        _require(not path.is_symlink() and path.is_file() and code in tracking["securities"])
        raw = path.read_bytes()
        body = json.loads(raw)
        _require(type(body) is dict and type(body.get("rows")) is list)
        earlier, tail = body["rows"], tracking["appearances"][code]
        before = -1
        for row in earlier + tail:
            _require(type(row) is dict and set(row)=={"snapshot_id","generated_at","strategy_name","provenance",*RANKS})
            _require(row["snapshot_id"] in scans)
            number, snap = scans[row["snapshot_id"]]
            _require(number >= before and row["generated_at"]==snap["generated_at"]
                     and row["provenance"]==snap["provenance"] and type(row["strategy_name"]) is str)
            before = number
            _require(all(row[k] is None or type(row[k]) in (int,float) and math.isfinite(row[k]) for k in RANKS))
        stats, canonical = _summary(code, earlier, tail)
        _require(_bytes(published)==_bytes(stats) and raw==canonical)
