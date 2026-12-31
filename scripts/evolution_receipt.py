"""Incremental replay keyed by the last published receipt, never a local flag.

A cache miss replays the entire experiment. The independent archive check always
replays everything. This is not a signature or protection against an operator
rewriting both the website and the archive.
"""
import hashlib
from importlib.metadata import version
from pathlib import Path
import sys

from screener import factor_research as research
from screener.research_lab import digest
from scripts import evolution_replay as replay, site_evolution as evo
from scripts.evolution_signals import require


def _algorithm():
    scripts = Path(__file__).parent
    code = [scripts/(name+".py") for name in (
        "evolution_receipt","evolution_replay","evolution_diagnostic","evolution_signals",
        "mining_signals","site_evolution","site_mining","site_cash","site_price_audit",
        "verify_evolution")]
    code.extend(sorted((scripts.parent/"screener").glob("*.py")))
    return digest([list(sys.version_info[:2]), version("exchange-calendars"),
                   [[p.name,hashlib.sha256(p.read_text(encoding="utf-8").encode()).hexdigest()]
                    for p in code]])


def fingerprint(archive, state):
    """Bind exact frozen bodies and referenced inputs, not a reselected window.

    The main restore separately checks the original sealed evidence and scans.
    Later receipts for observations not used in an old decision need not evict
    it. A newly available earlier label must not rewrite that decision.
    """
    registry = research.load_state(archive)
    evidence = {}
    for market,book in state["books"].items():
        records = book["cycles"] + book.get("mining",{}).get("rounds",[])
        if not records:
            continue
        panels = evo.Panels(Path(archive),registry,market)
        labels = replay._Labels(book,panels)
        labels.prepare(records)
        names = set(labels.decisions) | {i for r in records for i in r["inputs"]}
        inputs = {}
        for name in sorted(names):
            require(len(name)==11 and name.startswith(market+"_") and name[3:].isdigit(),
                    "Invalid replay reference")
            path = panels.base/"inputs"/(name+".json")
            require(not path.is_symlink() and path.is_file(),"Missing replay reference")
            inputs[name] = [registry["inputs"][name],hashlib.sha256(path.read_bytes()).hexdigest()]
        evidence[market] = dict(universe=panels.universe,inputs=inputs,history=labels.history)
    return digest(dict(algorithm=_algorithm(),state=state,evidence=evidence))


def check(archive, prior_archive, published, state, upper):
    """Only called inside a disposable, already verified study stage."""
    prior = Path(prior_archive)/evo.STATE
    previous = Path(published)/evo.FILE
    approved = None
    if prior.is_file() and previous.is_file():
        node = evo.read(prior)
        old = node["state"]
        require(node["hash"]==digest(old),"Old replay ledger changed")
        evo.ensure_prefix(old,state)
        receipt = evo.read(previous).get("replay_hash")
        if receipt and receipt==fingerprint(archive,old):
            approved = old
    counts = replay.audit_state(archive,state,upper,verified=approved)
    print("Verified training against original inputs",counts,
          "incremental" if approved is not None else "full",flush=True)
    return fingerprint(archive,state)
