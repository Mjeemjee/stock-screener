"""One private rolling settlement receipt. Never used for ranking or chart prices.

The enclosing verified Actions artifact is the trust boundary. The local digest
detects damage, and the independent replay checks the frozen strategy, dates,
basket identities, arithmetic and already reported results. Legacy archives
without a receipt continue to start at the public report.
"""
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
from pathlib import Path

from screener.risk import session_closes
from screener.tracking import COST_BPS, HORIZONS, TOP_N, evaluate_holding, instant
from scripts.verify_tracking_delivery import require
from scripts import site_cash, site_price_audit, site_us_pair

FILE = Path("settlement/latest.json")
FIELDS = ("generated_at", "protocol", "archives", "settled_through", "evaluations")


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":")).encode("utf-8")


def digest(data):
    return hashlib.sha256(encode(data)).hexdigest()


def projection(report):
    return {name: report[name] for name in FIELDS}


def _unique(items):
    value = dict(items)
    require(len(value) == len(items), "Duplicate settlement field")
    return value


def _read(root):
    file = Path(root)/FILE
    require(not file.is_symlink() and not file.parent.is_symlink(), "Linked settlement receipt")
    if not file.exists():
        require(not file.parent.exists(), "Missing private settlement receipt")
        return None
    receipt = json.loads(file.read_bytes(), object_pairs_hook=_unique)
    body = receipt["body"]
    require(set(receipt)=={"body","sha256","schema"} and type(receipt["schema"]) is int
            and receipt["schema"]==1 and set(body)==set(FIELDS) and digest(body)==receipt["sha256"],
            "Invalid settlement receipt")
    return body


def _key(row):
    return tuple(row[k] for k in ("snapshot_id","market","strategy_id","horizon"))


def _number(value):
    return type(value) in (int,float) and math.isfinite(value)


def _holding(fill, expected, start, end):
    require(fill["code"] == expected["code"], "Changed settlement holding")
    state, gain = fill["status"], fill["return_pct"]
    shape = {"code","status","return_pct"}
    if state == "matured":
        require(start and end, "Settlement before exit")
        a, b = fill["entry_price"], fill["exit_price"]
        require(_number(a) and a>0 and _number(b) and b>0 and _number(gain), "Invalid prices")
        expected_gain = evaluate_holding([[start,a,None,None,None,1], [end,b,None,None,None,1]],
                                         start,end,cost_bps=COST_BPS)
        require(expected_gain["status"]=="matured" and expected_gain["return_pct"]==gain,
                "Settlement net return changed")
        shape.update(("entry_price","exit_price"))
        if "price_evidence" in fill:
            require(fill["price_evidence"].get("source") in (site_cash.SOURCE,site_us_pair.SOURCE) or
                    (fill["code"]=="US.BKH" and fill["price_evidence"]["symbol"]=="US.HZN"),
                    "Unexpected corporate event evidence")
            shape.add("price_evidence")
    elif state=="no_trade":
        require(start and _number(gain) and gain==0, "Invalid no-trade settlement")
    else:
        require(gain is None, "Unknown return cannot have a value")
        if state == "missing_entry":
            require(start, "Entry not due")
        elif state in ("pending", "missing_exit"):
            require((state=="missing_exit")==bool(end), "Inconsistent settlement status")
            if start:
                require(_number(fill["entry_price"]) and fill["entry_price"]>0, "Invalid prior entry")
                shape.add("entry_price")
                if "entry_conflict" in fill:
                    conflict = fill["entry_conflict"]
                    observed = conflict["observed"]
                    require(set(conflict)=={"recorded","observed"}
                            and _number(conflict["recorded"]) and conflict["recorded"]==fill["entry_price"]
                            and type(observed) is list and observed
                            and all(_number(v) and v>0 and v!=conflict["recorded"] for v in observed)
                            and observed==sorted(set(observed)), "Malformed entry conflict")
                    shape.add("entry_conflict")
        else:
            raise ValueError("Unknown settlement status")
    require(set(fill)==shape, "Unexpected holding fields")


def _corporate_evidence(fill, row, side, when):
    """Rebuild the one supported corporate action from the pinned local receipt."""
    from scripts import site_hzn
    start = row["entry_date"]
    require(start in site_hzn.ANCHORS and site_hzn.CASES.get(row["snapshot_id"]) ==
            (side,start,row["exit_date"]), "Unexpected corporate action")
    prior = dict(code="US.BKH", status="missing_exit", return_pct=None,
                 entry_price=site_hzn.ANCHORS[start][0])
    original = {**row,"baskets":{side:{"holdings":[prior]}}}
    resolve = site_hzn.for_unresolved({"evaluations":[original]},when)
    require(resolve and resolve(row,side,prior)==fill, "Unverified corporate action")


def _check_row(row, expected, when, cash_dir=None, issuers=None):
    for field in expected:
        if field not in ("baskets","benchmark_pct"):
            require(type(row[field]) is type(expected[field]) and row[field]==expected[field],
                    "Changed settlement identity or schedule")
    require(set(row)==set(expected) and row["baskets"].keys()==expected["baskets"].keys(),
            "Unexpected settlement fields")
    start, end = row["entry_date"],row["exit_date"]
    value = row["benchmark_pct"]
    require(value is None or (end and _number(value) and value >= -100),
            "Invalid benchmark settlement")
    for side, basket in row["baskets"].items():
        base = expected["baskets"][side]
        count = len(base["holdings"])
        require(set(basket)==set(base) and type(basket["count"]) is int and
                len(basket["holdings"])==basket["count"]==count>0, "Changed settlement denominator")
        gains=[]
        for fill, ref in zip(basket["holdings"],base["holdings"]):
            _holding(fill,ref,start,end)
            if "price_evidence" in fill:
                if fill["price_evidence"].get("source")==site_cash.SOURCE:
                    site_price_audit.verify_fill(fill["code"],fill,start,end,COST_BPS,evidence_dir=cash_dir)
                elif fill["price_evidence"].get("source")==site_us_pair.SOURCE:
                    name = (issuers or {}).get((row["snapshot_id"],row["strategy_id"],fill["code"]))
                    require(row["prospective"] and row["market"]=="US" and name,"Missing US issuer")
                    site_us_pair.verify(fill,start,end,name,cash_dir,when)
                else:
                    _corporate_evidence(fill,row,side,when)
            if fill["return_pct"] is not None:
                gains.append(fill["return_pct"])
        complete = bool(end and len(gains)==count)
        require(basket["complete"] is complete and type(basket["known_count"]) is int
                and basket["known_count"]==len(gains) and
                (_number(basket["return_pct"]) and basket["return_pct"]==round(sum(gains)/count,6)
                 if complete else basket["return_pct"] is None), "Invalid basket settlement")


def _replay(body, records, now, *, root):
    # Import lazily to let site_tracking use this module from both CLI and tests.
    from scripts.site_tracking import evaluate_site
    when = instant(body["generated_at"])
    require(when<=now, "Future settlement receipt")
    protocol = body["protocol"]
    require(protocol["version"]==2 and protocol["cost_bps_per_side"]==COST_BPS and
            protocol["top_n"]==TOP_N and protocol["horizons"]==list(HORIZONS),
            "Changed settlement protocol")
    closed = {m:max((c,d) for d,c in session_closes(m).items() if c<=when) for m in ("US","HK")}
    require(body["settled_through"]=={m:d for m,(_,d) in closed.items()}, "Changed settlement clock")
    through = max(c for c,_ in closed.values())
    rows = {_key(row):row for row in body["evaluations"]}
    require(len(rows)==len(body["evaluations"]) and 0<len(body["archives"])<=len(records),
            "Duplicate or incomplete settlement receipt")
    issuers = site_us_pair.issuer_map(records)
    for saved, record in zip(body["archives"],records):
        require(all(saved[k]==record[k] for k in ("id","frozen_at","strategy_version","provenance",
                "complete_candidates")) and saved["generated_at"]==record["payload"]["generated_at"]
                and saved["candidate_count"]==sum(len(s["hits"]) for s in record["payload"]["strategies"])
                and instant(record["frozen_at"])<when+timedelta(seconds=1), "Unbound settlement archive")
        for expected in evaluate_site(record, {}, {}, through):
            row = rows.pop(_key(expected),None)
            require(row is not None,"Missing settlement row")
            _check_row(row,expected,when,Path(root)/"settlement",issuers)
    require(not rows, "Orphan settlement result")


def preserve(earlier, later, *, fallback=False):
    """A newer verified baseline may fill gaps, never remove or revise known returns."""
    prior = earlier["archives"]
    require(later["archives"][:len(prior)]==prior and earlier["protocol"]==later["protocol"],
            "Settlement history or protocol changed")
    current = {_key(row):row for row in later["evaluations"]}
    for old in earlier["evaluations"]:
        row = current.get(_key(old))
        require(row and row["strategy_version"]==old["strategy_version"] and
                all(old[k] is None or old[k]==row[k] for k in ("entry_date","exit_date","benchmark_pct",
                    "scheduled_entry_date","scheduled_exit_date")) and
                row["baskets"].keys()==old["baskets"].keys(), "Prior settlement or benchmark changed")
        for side, basket in old["baskets"].items():
            holdings = row["baskets"][side]["holdings"]
            require(len(holdings)==len(basket["holdings"]), "Settlement basket size changed")
            for before, after in zip(basket["holdings"],holdings):
                require(before["code"]==after["code"], "Settlement holding order changed")
                if before["return_pct"] is not None:
                    require(before==after, "Previously settled return changed")
                elif "entry_price" in before:
                    # Only a pinned corporate event can explain a price-basis
                    # change. _corporate_evidence verifies the corresponding pair.
                    event = after.get("price_evidence",{})
                    require(before["entry_price"]==after.get("entry_price") or
                            (after["status"]=="matured" and after["code"]=="US.BKH" and
                             event.get("original_entry_price")==before["entry_price"]),
                            "Known entry lost or changed")
                    # Fallback is not a new quote. A prior or equal-time candidate
                    # cannot clear a warning while its return is still unknown.
                    if (fallback and before.get("entry_conflict") and after["return_pct"] is None
                            and instant(later["generated_at"]) <= instant(earlier["generated_at"])):
                        require(after.get("entry_conflict") == before["entry_conflict"],
                                "Fallback would erase a recorded opening conflict")


def _public_prices(root, public, records, now):
    """A private ledger older than the site may lack receipts that the site now depends on."""
    issuers = None
    for row in public.get("evaluations",()):
        for basket in row.get("baskets",{}).values():
            for h in basket["holdings"]:
                if h.get("price_evidence",{}).get("source")==site_cash.SOURCE:
                    site_price_audit.verify_fill(h["code"],h,row["entry_date"],row["exit_date"],
                                                 COST_BPS,evidence_dir=Path(root)/"settlement")
                elif h.get("price_evidence",{}).get("source")==site_us_pair.SOURCE:
                    if issuers is None:
                        issuers = site_us_pair.issuer_map(records)
                    name = issuers.get((row["snapshot_id"],row["strategy_id"],h["code"]))
                    when = instant(public["generated_at"])
                    require(row["prospective"] and row["market"]=="US" and name and when<=now,
                            "Unbound public US pair")
                    site_us_pair.verify(h,row["entry_date"],row["exit_date"],name,Path(root)/"settlement",when)


def baseline(root, public, records, now):
    """Use only a verified extension of the public history, including failed-deploy suffixes."""
    body = _read(root)
    if body is None:
        _public_prices(root,public,records,now)
        return public
    _replay(body, records, now, root=root)
    if instant(body["generated_at"]) < instant(public["generated_at"]):
        preserve(body,public)
        _public_prices(root,public,records,now)
        return public
    preserve(public,body)
    return {**public, **body}


def guard(newer, selected, public=None):
    """Reject fallback if a rejected artifact contains any additional known result."""
    before = _read(newer)
    if before is None:
        return
    after = _read(selected)
    if public is not None and (after is None or instant(public["generated_at"])>instant(after["generated_at"])):
        after=public
    require(after is not None,"Fallback would remove an unpublished settlement receipt")
    preserve(before,after,fallback=True)


def save(root, previous, result, records, now):
    """Call only after verify_delivery and the unchanged-study checks."""
    body = projection(result)
    _replay(body,records,now,root=root)
    preserve(previous,body)
    file = Path(root)/FILE
    require(not file.is_symlink() and not file.parent.is_symlink(), "Linked settlement receipt")
    file.parent.mkdir(parents=True,exist_ok=True)
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=file.parent,prefix="stage-") as work:
        staged = Path(work)/file.name
        staged.write_bytes(encode(dict(schema=1,body=body,sha256=digest(body))))
        staged.replace(file)


def import_seal(source, destination, incoming):
    """Retain the unpublished settlement suffix when restoring a backup manually."""
    current, before = _read(source), _read(destination)
    if current is None:
        require(before is None, "Backup predates the private settlement receipt")
        return
    now = datetime.now(timezone.utc)
    _replay(current,incoming,now,root=source)
    if before is not None:
        _replay(before,incoming,now,root=destination)
        require(instant(before["generated_at"])<=instant(current["generated_at"]),
                "Outdated settlement receipt")
        preserve(before,current,fallback=True)
    site_price_audit.preserve_cash(Path(source)/"settlement",Path(destination)/"settlement")
    save(destination,before or current,current,incoming,now)
