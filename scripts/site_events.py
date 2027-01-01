"""Protect open website positions against post-termination quote echoes.

Do not change the frozen screener engine, stored bars or prior reports.
This module has no I/O. Read the issuer from each frozen strategy, never
from the latest ticker lookup, which may now denote a different company.
"""
from copy import deepcopy

# First session without a regular opening in this issuer's original shares.
# BKH changed ticker without a CUSIP change. Only a validated *whole* HZN
# pair may settle across the transition, never a stale old-ticker quote.
# Archived summaries without a version were generated from edition 1.
# For a later announcement add a new edition, retaining the old one for restore.
EDITION = 1
EDITIONS = {1: {
    "US.ACA": ("Arcosa, Inc.", 20261023,
               "https://www.sec.gov/Archives/edgar/data/1739445/000114036126040596/ef20084131_8k.htm"),
    "US.ATKR": ("Atkore Inc.", 20261019,
                "https://www.sec.gov/Archives/edgar/data/1666138/000166613826000041/atkr-20261019.htm"),
    "US.ITGR": ("Integer Holdings Corporation", 20261117,
                "https://www.sec.gov/Archives/edgar/data/1114483/000095010326017597/dp256691_8k.htm"),
    "US.NWE": ("Northwestern Energy Group, Inc.", 20261116,
               "https://www.sec.gov/Archives/edgar/data/1993004/000199300426000072/nwe-20261113.htm"),
    "US.OGN": ("Organon & Co.", 20261211,
               "https://www.sec.gov/Archives/edgar/data/1821825/000119312526493929/d269449d8k.htm"),
    "US.TECH": ("Bio-Techne Corp", 20261202,
                "https://www.sec.gov/Archives/edgar/data/842023/000114036126046493/ef20086889_8k.htm"),
    "US.BKH": ("黑山", 20261116,
               "https://www.sec.gov/Archives/edgar/data/1130464/000110465926127601/tm2629827d1_8k.htm"),
}}
EVENTS = dict(EDITIONS[EDITION])


def issuer_rules(records, *, table=None):
    events = EVENTS if table is None else table
    return {(r["id"], strategy["meta"]["id"], h["code"]): events[h["code"]][1]
            for r in records for strategy in r["payload"]["strategies"] for h in strategy["hits"]
            if h["code"] in events and h.get("name") == events[h["code"]][0]}


def blocked(rules, row, code, day):
    if not day or row["market"] != "US" or code not in EVENTS:
        return False
    first = rules.get((row["snapshot_id"], row["strategy_id"], code))
    return first is not None and day >= first


def _key(row):
    return tuple(row[k] for k in ("snapshot_id", "market", "strategy_id", "horizon"))


def _prior(before, row, side, i, code):
    if not before:
        return None
    if (before["strategy_version"] != row["strategy_version"] or
            any(before[k] is not None and before[k] != row[k] for k in ("entry_date", "exit_date", "scheduled_entry_date", "scheduled_exit_date"))):
        raise ValueError("Corporate event changed settlement identity")
    old = before["baskets"][side]["holdings"][i]
    if old["code"] != code:
        raise ValueError("Corporate event changed frozen holdings")
    return old


def _replacement(row, side, now, prior, lost_entry, hzn):
    code = now["code"]
    if prior and prior["return_pct"] is not None:
        # Includes zero-return no-trade entries even with a still-open horizon.
        return deepcopy(prior)
    if lost_entry:
        return dict(code=code, status="missing_entry", return_pct=None)
    if not row["exit_date"]:
        # Never lose a pre-event entry when the original symbol vanishes.
        return deepcopy(prior) if prior and "entry_price" in prior else now
    if prior and code == "US.BKH" and hzn:
        verified = hzn(row, side, prior)
        if verified is not None:
            return verified
    if prior and prior["status"] == "missing_exit":
        return deepcopy(prior)
    if now["status"] == "no_trade" and not (prior and "entry_price" in prior):
        return now
    # Preserve a documented pre-event entry. A missing exit is not zero.
    source = prior if prior and "entry_price" in prior else now
    if "entry_price" in source:
        return dict(code=code, status="missing_exit", entry_price=source["entry_price"], return_pct=None)
    return dict(code=code, status="missing_entry", return_pct=None)


def protect(rows, old, rules, *, hzn=None):
    """After fixed_results, edit only newly evaluated rows and never prior holdings."""
    previous = {_key(r): r for r in old["evaluations"]}
    for row in rows:
        if row["market"] != "US" or not row["entry_date"]:
            continue
        before = previous.get(_key(row))
        for side, basket in row["baskets"].items():
            holdings = basket["holdings"]
            changed = False
            for i, h in enumerate(holdings):
                code = h["code"]
                lost_entry = blocked(rules, row, code, row["entry_date"])
                if not lost_entry and not blocked(rules, row, code, row["exit_date"] or row["scheduled_exit_date"]):
                    continue
                prior = _prior(before, row, side, i, code)
                replacement = _replacement(row, side, h, prior, lost_entry, hzn)
                if replacement != h:
                    holdings[i] = replacement
                    changed = True
            if changed:
                if len(holdings) != basket["count"]:
                    raise ValueError("Corporate event changed basket denominator")
                gains = [h["return_pct"] for h in holdings if h["return_pct"] is not None]
                complete = bool(row["exit_date"] and gains) and len(gains) == len(holdings)
                basket.update(known_count=len(gains), complete=complete,
                              return_pct=round(sum(gains) / len(holdings), 6) if complete else None)
    return rows



def protect_lab(rows, records):
    """Only block the retired issuer identified in this particular frozen trial."""
    rules = issuer_rules(records)
    baselines = {(r["id"], t["trial_id"]): t["baseline_id"]
                 for r in records for t in r["payload"]["lab"]["trials"]}
    for row in rows:
        source, trial = row["snapshot_id"], row["trial_id"]
        for side, strategy in (("branch", trial), ("parent", baselines[source, trial])):
            basket = row[side]
            for i, h in enumerate(basket["holdings"]):
                first = rules.get((source, strategy, h["code"]))
                if first is None or row["exit_date"] < first:
                    continue
                lost = row["entry_date"] >= first
                if lost or row["due"]:
                    basket["holdings"][i] = _replacement(row, side, h, None, lost, None)
                    basket["complete"] = False
                    basket["return_pct"] = None
                    basket["known_count"] = sum(v["return_pct"] is not None for v in basket["holdings"])


def event_gaps(rows, rules, *, table=None):
    """Explanations for the exact frozen issuer and window. Never a replacement price."""
    events = EVENTS if table is None else table
    links = []
    for row in rows:
        if not row["prospective"] or row["market"] != "US":
            continue
        seen = set()
        for basket in row["baskets"].values():
            for h in basket["holdings"]:
                code = h["code"]
                if code in seen or code not in events:
                    continue
                if h["status"] == "missing_entry":
                    day = row["entry_date"]
                elif h["status"] == "missing_exit":
                    day = row["exit_date"]
                elif code=="US.NWE" and h["status"]=="matured":
                    # The public projection withholds two previously sealed vendor echoes.
                    day = row["exit_date"]
                else:
                    continue
                _, first, filing = events[code]
                if (not day or day < first or
                        rules.get((row["snapshot_id"],row["strategy_id"],code))!=first):
                    continue
                seen.add(code)
                links.append(dict(snapshot_id=row["snapshot_id"], strategy_id=row["strategy_id"],
                                  horizon=row["horizon"], code=code, first=first, filing=filing))
    return sorted(links,key=lambda v:(v["snapshot_id"],v["strategy_id"],v["horizon"],v["code"]))

def historical_reviews(rows, rules, table):
    """Notice only. A fill booked before a corporate action became known stays sealed."""
    notes = []
    for row in rows:
        if not row["prospective"] or row["market"]!="US" or not row["exit_date"]:
            continue
        for side, basket in row["baskets"].items():
            for h in basket["holdings"]:
                code = h["code"]
                first = rules.get((row["snapshot_id"],row["strategy_id"],code))
                if (not first or first>row["exit_date"] or code not in table
                        or h["status"]!="matured" or "price_evidence" in h
                        or code=="US.NWE"):  # Existing public projection already withholds NWE.
                    continue
                notes.append(dict(snapshot_id=row["snapshot_id"],strategy_id=row["strategy_id"],
                                  horizon=row["horizon"],side=side,code=code,first=first,
                                  entry=row["entry_date"],exit=row["exit_date"],filing=table[code][2]))
    return sorted(notes,key=lambda n:(n["snapshot_id"],n["strategy_id"],n["horizon"],n["code"],n["side"]))


def annotate(records, tracking):
    refresh = tracking["history_refresh"]
    rules = issuer_rules(records)
    refresh["event_edition"] = EDITION
    refresh["event_gaps"] = event_gaps(tracking["evaluations"],rules)
    refresh["event_reviews"] = historical_reviews(tracking["evaluations"],rules,EVENTS)


def verify_notes(records, tracking, *, restoring=False):
    refresh = tracking.get("history_refresh",{})
    version = refresh.get("event_edition")
    if version is None and not any(k in refresh for k in ("event_gaps","event_reviews","event_edition")):
        return  # Legacy data published before event annotations.
    if version is None:
        if "event_reviews" in refresh or "event_edition" in refresh:
            raise ValueError("Unversioned historical reviews")
        table = EDITIONS[1] if restoring else EVENTS
    else:
        if type(version) is not int or version not in EDITIONS or (not restoring and version!=EDITION):
            raise ValueError("Unsupported event edition")
        table = EDITIONS[version] if restoring else EVENTS
    rules = issuer_rules(records,table=table)
    if refresh.get("event_gaps") != event_gaps(tracking["evaluations"],rules,table=table):
        raise ValueError("Issuer explanation differs from the frozen listing")
    if version is not None and refresh.get("event_reviews") != historical_reviews(tracking["evaluations"],rules,table):
        raise ValueError("Unexpected historical review")
