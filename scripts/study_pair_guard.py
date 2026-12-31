"""Whole-source settlement checks for the paper studies."""
import json
from pathlib import Path

from screener.daily_bars import usable_open
from scripts.site_pairs import add_source


def load_sources(history, cache, now, *, long=False, symbols=None):
    """Charts, including legacy untagged replies, cannot independently prove a fill."""
    sources = {}
    for market in ("us", "hk"):
        path = Path(history) / (market + ".json")
        if path.is_file():
            for node in json.loads(path.read_text(encoding="utf-8-sig"))["stocks"]:
                if symbols is None or node["code"] in symbols:
                    add_source(sources, node, now)
    for path in Path(cache).glob("*.json"):
        if long and (path.name.startswith("_") or (symbols is not None and path.stem not in symbols)):
            continue
        node = json.loads(path.read_text(encoding="utf-8-sig"))
        if long:
            if node.get("code", path.stem) != path.stem:
                raise ValueError("Mismatched long-study quote")
            node["code"] = path.stem
        if symbols is None or node["code"] in symbols:
            add_source(sources, node, now)
    return sources


def whole(sources, code, entry, end, prior=None):
    """Do not settle from a cache plus a lone exit or a disputed zero-volume entry."""
    replies = sorted(sources.get(code, ()), key=lambda r: next(reversed(r)), reverse=True)
    matches = [r for r in replies if usable_open(r.get(entry))]
    if not matches or len({bool(r[entry][5]) for r in matches}) != 1:
        return []
    if not matches[0][entry][5]:
        return [] if prior and "entry_price" in prior else list(matches[0].values())
    if end and len({bool(r[end][5]) for r in replies if usable_open(r.get(end))}) > 1:
        return []
    return next((list(r.values()) for r in matches if not end or usable_open(r.get(end), traded=True)), [])


def lab_observations(rows, old, sources):
    from screener.tracking import evaluate_holding
    previous = {(r["trial_id"], r["entry_date"]): r for r in old["observations"]}
    for row in rows:
        start, end = row["entry_date"], row["exit_date"] if row["due"] else None
        before = previous.get((row["trial_id"], start))
        for side in ("branch", "parent"):
            basket = row[side]
            if not basket["count"]:
                continue
            for i, h in enumerate(basket["holdings"]):
                prior = before[side]["holdings"][i] if before else None
                if prior and prior["return_pct"] is not None:
                    basket["holdings"][i] = prior
                    continue
                if not end and h["status"] == "pending" and "entry_price" not in h:
                    continue
                code = h["code"]
                bars = whole(sources, code, start, end, prior)
                if not bars and prior and "entry_price" in prior:
                    updated = dict(status="missing_exit" if end else "pending", return_pct=None,
                                   entry_price=prior["entry_price"])
                else:
                    updated = evaluate_holding(bars, start, end)
                basket["holdings"][i] = dict(code=code, **updated)
            gains = [h["return_pct"] for h in basket["holdings"] if h["return_pct"] is not None]
            done = row["due"] and len(gains) == basket["count"]
            basket.update(known_count=len(gains), complete=done,
                          return_pct=round(sum(gains)/len(gains), 6) if done else None)


def missing_long(prior, sources, required, through):
    """A fully populated unsigned price cache must not suppress the needed retry."""
    for row in prior:
        a, b = row["entry_date"], row["exit_date"]
        if b > through[row["market"]]:
            continue
        for basket in (*row["baskets"].values(), row["stress"]):
            for h in basket["holdings"]:
                code = h["code"]
                if h["return_pct"] is not None or whole(sources, code, a, b, h):
                    continue
                req = required.setdefault(code, {})
                req[a] = req.get(a, False) or "entry_price" in h
                req[b] = True


class ResearchQuotes:
    """One original reply per trade. A chart can veto a reported trade, never prove one."""
    def __init__(self, now):
        self.now, self.sources, self.volumes = now, {}, {}
        self.audit = None

    def observe(self, code, rows):
        observed = self.volumes.setdefault(code, {})
        for date, bar in rows.items():
            if usable_open(bar):
                # Keep both sides of an unresolved halt/trade conflict across cache refreshes.
                observed[date] = observed.get(date, 0) | (2 if bar[5] else 1)

    def add(self, node):
        from screener.daily_bars import price_rows
        from screener.risk import completed_bars
        code = node["code"]
        self.observe(code, price_rows(completed_bars(node["bars"], code[:2], self.now)))
        add_source(self.sources, node, self.now)
        if node.get("settlement_bars"):
            self.observe(code, price_rows(completed_bars(node["settlement_bars"], code[:2], self.now)))
        flags = self.volumes[code]
        for k, v in node.get("volume_flags", {}).items():
            if type(v) is not int or v not in (1, 2, 3):
                raise ValueError("Invalid source flags")
            flags[int(k)] = flags.get(int(k), 0) | v

    def latest(self, code):
        return list(max(self.sources.get(code, ()), key=lambda r: next(reversed(r)), default={}).values())

    def panel(self, code):
        """Do not assemble the 61-session signal window from different price scales."""
        from screener.research_validation import last_completed
        from screener.risk import exchange_calendar
        flags = self.volumes.get(code, {})
        market = code[:2]
        day = last_completed(market, self.now)
        expected = [int(d.strftime("%Y%m%d")) for d in exchange_calendar(market).sessions_window(str(day), -61)]
        replies = [r for r in self.sources.get(code, ()) if list(r)[-61:] == expected
                   and all(flags.get(d) == 2 for d in expected)]
        return list(max(replies, key=lambda r: next(reversed(r)), default={}).values())

    def pair(self, code, start, end, prior=None):
        """Never change a previously recorded opening, even for a revised adjusted series."""
        flags = self.volumes.get(code, {})
        if flags.get(start) == 3 or (end and flags.get(end) == 3 and flags.get(start) != 1):
            return []
        replies = self.sources.get(code, ())
        if prior and "entry_price" in prior:
            replies = [r for r in replies if usable_open(r.get(start), traded=True)
                       and r[start][1] == prior["entry_price"]]
        for r in sorted(replies, key=lambda r: next(reversed(r)), reverse=True):
            if not usable_open(r.get(start)):
                continue
            if not r[start][5] or not end:
                return [r[start]]
            if usable_open(r.get(end), traded=True):
                return [r[start], r[end]]
        return []

    def evidence(self, code, pairs, raw, chart):
        """A merged chart does not inherit a source label. Retain its evidence separately."""
        from screener.daily_bars import price_rows
        self.observe(code, price_rows(raw))
        flags = self.volumes.get(code, {})
        dates = sorted({d for pair in pairs for d in pair if d in flags})
        node = {"volume_flags": {str(d): flags[d] for d in dates}} if dates else {}
        if raw:
            if raw == chart:
                node["single_source"] = True
            else:
                node["settlement_bars"] = raw
        return node

    def fill(self, code, start, end, prior, cost):
        from screener.tracking import evaluate_holding
        if prior and prior["return_pct"] is not None:
            return {k: v for k, v in prior.items() if k != "code"}
        bars = self.pair(code, start, end, prior)
        if not bars and end:
            if self.audit is not None:
                proof = self.audit.resolve(code,start,end,prior,cost,self.volumes.get(code, {}))
                if proof:
                    return {k:v for k,v in proof.items() if k!="code"}
            # An uncontested entry remains useful even with a disputed or absent exit.
            bars = self.pair(code, start, None, prior)
            end_for_price = None
        else:
            end_for_price = end
        result = evaluate_holding(bars, start, end_for_price, cost_bps=cost)
        if end and result["status"] == "pending":
            result["status"] = "missing_exit"
        if not bars and prior and "entry_price" in prior:
            result = dict(status="missing_exit" if end else "pending", return_pct=None,
                          entry_price=prior["entry_price"])
        return result


def research_quotes(history, cache, now, members):
    evidence = ResearchQuotes(now)
    for market in ("us", "hk"):
        path = Path(history) / (market + ".json")
        if path.is_file():
            for node in json.loads(path.read_text(encoding="utf-8-sig"))["stocks"]:
                if node["code"] in members:
                    evidence.add(node)
    for code in members:
        path = Path(cache)/(code+".json")
        if path.exists():
            node = json.loads(path.read_text(encoding="utf-8-sig"))
            if node["code"] != code:
                raise ValueError("Mismatched fixed-pool price file")
            evidence.add(node)
    return evidence
