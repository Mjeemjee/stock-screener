"""Read-only, offline OHLC checks for market snapshots and long-study caches."""
import argparse
from datetime import date
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from screener.daily_bars import detect_single_day_spikes, detect_split_jumps

DEFAULT_HISTORY = ROOT / "portfolio-board/public/data/history"
DEFAULT_OUT = ROOT / "reports/screener-ops-20261214"
CATEGORIES = ("split_jumps", "single_day_spikes", "intraday_moves", "violations")
SYMBOL = re.compile(r"(?:HK|US)\.[A-Z0-9][A-Z0-9.-]{0,30}|[A-Z0-9^]{1,12}")


def _violation(row, last):
    if not isinstance(row, list) or len(row) < 6:
        return "row_shape"
    day, o, h, l, c, v = row[:6]
    if type(day) is not int or not 10000101 <= day <= 99991231:
        return "date"
    try:
        date(day // 10000, day // 100 % 100, day % 100)
    except ValueError:
        return "date"
    if day <= last:
        return "date_order"
    if not all(type(p) in (float, int) and 0 < p < math.inf for p in (o, h, l, c)):
        return "price"
    if h < max(o, c) or l > min(o, c):
        return "ohlc"
    if type(v) not in (float, int) or not 0 <= v < math.inf:
        return "volume"


def _events(result, source, code, bars):
    spikes = set(detect_single_day_spikes(bars))
    jumps = set(detect_split_jumps(bars))
    for i in range(1, len(bars)):
        prev, row = bars[i - 1], bars[i]
        day = row[0]
        if day in spikes:
            category = "single_day_spikes"
        elif prev[0] in spikes:
            continue  # the reversing leg belongs to the same spike
        elif day in jumps:
            category = "split_jumps"
        elif row[4] / prev[4] >= 1.8 or row[4] / prev[4] <= 0.55:
            category = "intraday_moves"
        else:
            continue
        event = {"source": source, "code": code, "previous_date": prev[0], "date": day,
                 "previous_close": prev[4], "open": row[1], "close": row[4],
                 "high": row[2], "low": row[3], "previous_volume": prev[5], "volume": row[5]}
        if day in spikes:
            event.update(next_date=bars[i + 1][0], next_close=bars[i + 1][4])
        result[category].append(event)


def _scan(result, source, code, bars):
    if not isinstance(code, str) or not SYMBOL.fullmatch(code):
        code = "unknown"
        result["violations"].append({"source": source, "code": code, "reason": "symbol"})
    if not isinstance(bars, list) or not bars:
        result["violations"].append({"source": source, "code": code, "reason": "missing_bars"})
        return
    result["summary"]["series"] += 1
    result["summary"]["bars"] += len(bars)
    last, segment = 0, []
    for i, row in enumerate(bars):
        reason = _violation(row, last)
        if reason:
            result["violations"].append({"source": source, "code": code, "row_index": i, "reason": reason})
            _events(result, source, code, segment)
            segment = []
        else:
            segment.append(row)
            last = row[0]
    _events(result, source, code, segment)


def _series(data, name):
    if name == "index.json":
        for code, node in sorted(data["indexes"].items()):
            yield code, node.get("bars")
    elif name.startswith("long_study/"):
        yield Path(name).stem, data.get("bars")
    else:
        for stock in data["stocks"]:
            yield stock.get("code"), stock.get("bars")


def audit(history_dir=DEFAULT_HISTORY, long_study_dir=None):
    """Only emit fixed relative file identifiers, validated symbols and numeric evidence."""
    history = Path(history_dir)
    files = {name: history / name for name in ("hk.json", "us.json", "index.json")}
    result = {key: [] for key in CATEGORIES}
    summary = result["summary"] = {"series": 0, "bars": 0}
    hashes, errors = {}, {}
    if long_study_dir is not None:
        directory = Path(long_study_dir)
        if (directory / "prices").is_dir():
            directory /= "prices"
        caches = [p for p in sorted(directory.glob("*.json"))
                  if p.stem.startswith(("US.", "HK.")) and SYMBOL.fullmatch(p.stem)]
        if not caches:
            errors["long_study/prices"] = "unavailable"
        for path in caches:
            files["long_study/prices/" + path.name] = path
    for name, path in files.items():
        try:
            raw = path.read_bytes()
            hashes[name] = sha256(raw).hexdigest()
            series = list(_series(json.loads(raw), name))
            if not series:
                errors[name] = "empty"
            for code, bars in series:
                _scan(result, name, code, bars)
        except OSError:
            errors[name] = "unavailable"
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            errors[name] = "invalid"
    result["status"] = ("unavailable" if not summary["series"] else "partial" if errors else "available")
    result["sha256"], result["input_errors"] = hashes, errors
    for key in CATEGORIES:
        summary[key] = len(result[key])
    codes = sorted({e["code"] for e in result["split_jumps"]})
    summary.update(split_symbols=len(codes), split_codes=codes)
    return result


def render_report(result):
    s = result["summary"]
    lines = ["# M17 港美股历史日 K 洁净审计", "",
             f"输入状态 `{result['status']}`，共 {s['series']} 条序列、{s['bars']} 根日 K。",
             f"疑似未复权拆合股隔夜断层涉及 **{s['split_symbols']} 个标的**，共 {s['split_jumps']} 处。"
             f"单日尖峰 {s['single_day_spikes']} 处，盘中大幅波动 {s['intraday_moves']} 处，"
             f"不变量违例 {s['violations']} 处。", "",
             "开盘与收盘相对昨收均达到 1.8 倍或均低至 0.55 倍时，标记为疑似断层。"
             "若日高至少为日低的 1.5 倍且成交量超过前日 10 倍，单列为剧烈波动复核。"
             "前后收盘相差不超过 35%、中间整根偏离且次日跳回的尖峰仅计一次。"
             "分类依据为行情形态，公司行动仍需核实。", ""]
    for key, label in zip(CATEGORIES[:3], ("疑似未复权拆合股", "单日尖峰", "盘中大幅波动（排除拆股误报）")):
        lines.extend(["## " + label, ""])
        if result[key]:
            lines.extend(["| 来源 | 标的 | 前日 → 当日 | 昨收 | 今开 | 今收 | 次收 |",
                          "|---|---|---|---:|---:|---:|---:|"])
            for e in result[key]:
                lines.append(f"| {e['source']} | {e['code']} | {e['previous_date']} → {e['date']} | "
                             f"{e['previous_close']} | {e['open']} | {e['close']} | {e.get('next_close', '—')} |")
        else:
            lines.append("未检出。" if s["series"] else "无可用数据。")
        lines.append("")
    lines.extend(["## 输入核验", "", "日期、价格、OHLC 及成交量违例的行号与原因见 `history_hygiene.json`。", ""])
    for name, error in result["input_errors"].items():
        lines.append(f"- `{name}` 输入异常（{error}）")
    for name, digest in result["sha256"].items():
        lines.append(f"- `{name}` SHA-256 `{digest}`")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history-dir", type=Path, default=DEFAULT_HISTORY)
    parser.add_argument("--long-study-dir", type=Path)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    result = audit(args.history_dir, args.long_study_dir)
    payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2, sort_keys=True) + "\n"
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, content in (("history_hygiene.json", payload), ("M17-HISTORY-HYGIENE.md", render_report(result))):
        (args.out_dir / name).write_bytes(content.encode("utf-8"))
    print(result["status"], result["summary"])
    return 0 if result["status"] != "unavailable" else 1


if __name__ == "__main__":
    raise SystemExit(main())
