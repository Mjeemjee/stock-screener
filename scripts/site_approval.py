"""Turn an owner's reviewed lab change into an approval only after it reaches main.

There are two durable stores. The verified cumulative backup gets an intent.
Only an exact match in the checked-out policy can confirm it. This code never
edits a policy, invokes Git, approves a new proposal, or submits a trade.
"""
import json
from pathlib import Path

from screener import research_lab as lab
from screener.factor_research import read_sealed
from screener.market_policy import RULES_PATH
from screener.tracking import instant
from scripts.verify_tracking_delivery import require


def _trial(state, identity):
    matches=[p for p in state["trials"] if p["id"]==identity]
    require(len(matches)==1,"Missing reviewed lab trial")
    return matches[0]


def intent(config, state, identity):
    p = _trial(state,identity)
    policy = json.loads(Path(config).read_bytes())
    change = policy["promotions"][p["root_id"]][p["market"]]
    require(p["status"]=="approved" and change["trial_id"]==identity, "Unexpected policy draft")
    return dict(root=p["root_id"],market=p["market"],promotion=change,event=state["events"][-1])


def receipts(archive, state):
    found = {}
    for path in sorted((Path(archive)/"lab/approvals").glob("*.json")):
        require(not path.is_symlink() and not path.parent.is_symlink(), "Linked lab intent")
        proof=read_sealed(path)
        require(path.stem==lab.digest(proof) and set(proof)=={"root","market","promotion","event"},
                "Invalid pending lab intent")
        change,e=proof["promotion"],proof["event"]
        p=_trial(state,change["trial_id"])
        pin=p["assessments"][-1]
        require(set(change)=={"trial_id","params","base_params","approved_at","definition_hash","evidence_hash","actor"}
                and p["definition_hash"]==change["definition_hash"] and pin["hash"]==change["evidence_hash"]
                and proof["market"]==p["market"] and proof["root"]==p["root_id"] and p["params"]==change["params"]
                and all(pin["gates"].values()) and change["actor"] and instant(change["approved_at"])>=instant(p["created_at"])
                and e==dict(trial_id=p["id"],action="approve",actor=change["actor"],at=change["approved_at"],
                            evidence_hash=pin["hash"]), "Inconsistent lab approval intent")
        lab.validate_params(change["base_params"],change["params"])
        found[path.stem]=proof
    return found


def confirmations(archive,state,rules_path=RULES_PATH):
    """Read verified events only. No change to the lab registry or to any rule."""
    drafts = receipts(archive,state)
    live = json.loads(Path(rules_path).read_bytes()).get("promotions",{})
    events = []
    for root, markets in live.items():
        for market, change in markets.items():
            p=_trial(state,change["trial_id"])
            if p["status"]=="approved":
                require(p["root_id"]==root and p["market"]==market and p["params"]==change["params"]
                        and p["definition_hash"]==change["definition_hash"]
                        and p["assessments"][-1]["hash"]==change["evidence_hash"]
                        and any(e.get("action")=="approve" and e.get("trial_id")==p["id"]
                                and e.get("actor")==change["actor"] and e.get("at")==change["approved_at"]
                                and e.get("evidence_hash")==change["evidence_hash"] for e in state["events"]),
                        "Live rule does not match its approval")
                continue
            matched = [v["event"] for v in drafts.values()
                       if v["root"]==root and v["market"]==market and v["promotion"]==change]
            require(len(matched)==1 and p["status"]=="review","Missing proof for a deployed policy")
            events.append(matched[0])
    return sorted(events,key=lambda e:instant(e["at"]))


def reconcile(archive, rules_path=RULES_PATH):
    state=lab.load_state(archive)
    approved=confirmations(archive,state,rules_path)
    for event in approved:
        _trial(state,event["trial_id"])["status"]="approved"
        state["events"].append(event)
    if approved:
        lab.save_state(archive,state)
        print("Confirmed reviewed policies already on main",len(approved))
    return len(approved)
