"""Apply exactly one existing manual review, without running the screening pipeline.

Run after scripts.site_restore. Only an owner-approved lab trial may update
market_rules.json. A factor decision never changes a trading rule.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import tempfile

from screener import factor_research as research, research_lab as lab, research_review
from screener import research_validation as validation
from screener.market_policy import RULES_PATH
from screener.risk import HISTORY_DIR
from screener.tracking import ARCHIVE_DIR, instant
from scripts import study_reports
from scripts.site_restore import install
from scripts.verify_tracking_delivery import require


def diagnose(program, state, archive, staged, history, now):
    """Seal a retrospective diagnostic. Discard any temporary cache repairs."""
    market = program["market"]
    universe = state["universes"][market]
    # Use the very same completed bars and fixed pool as the daily paper study.
    # factor_prices may repair its cache, so it receives only a disposable copy.
    prices = archive / "research/prices"
    if prices.is_dir():
        shutil.copytree(prices, staged / "research/prices")
    stocks, _ = study_reports.factor_prices(
        {"universes": {market: universe}}, staged, history, now)
    result = validation.historical_diagnostic(
        program, universe["members"], stocks, market, now, research.policy())
    require(result["kind"] == "retrospective_diagnostic" and
            result["status"] in ("available", "insufficient_data") and
            instant(result["as_of"]) == now, "Invalid diagnostic")
    relative = Path("research/diagnostics") / (program["id"] + ".json")
    require(not (archive / relative).exists(), "Diagnostic already exists")
    research.sealed(staged / relative, result)
    require(research.read_sealed(staged / relative) == result, "Diagnostic write failed")
    return relative, result["status"]


def apply(kind, *, archive=ARCHIVE_DIR, history=HISTORY_DIR, rules_path=RULES_PATH,
          env=None, now=None, prepare_lab=False):
    """Keep the original actor, hash, evidence gates and proposal-card checks."""
    env = os.environ if env is None else env
    now = now or datetime.now(timezone.utc)
    require(kind in ("research", "lab") and now.tzinfo is not None, "Invalid review request")
    factor = kind == "research"
    actor = env.get("RESEARCH_ACTOR" if factor else "REVIEW_ACTOR", "")
    decision = env.get("RESEARCH_DECISION" if factor else "DECISION", "")
    identity = env.get("RESEARCH_PROGRAM" if factor else "TRIAL_ID", "")
    evidence = env.get("RESEARCH_EVIDENCE" if factor else "EVIDENCE_HASH", "")
    require(isinstance(actor, str) and actor.strip() and actor == actor.strip(),
            "Missing authenticated reviewer")
    if env.get("GITHUB_ACTIONS") == "true":
        require(env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
                and env.get("GITHUB_REF") == "refs/heads/main"
                and env.get("GITHUB_ACTOR") == actor
                and env.get("GITHUB_TRIGGERING_ACTOR") == actor
                and actor.casefold() == env.get("GITHUB_REPOSITORY_OWNER", "").casefold(),
                "Unauthenticated manual decision")
    start = factor and decision == "start"
    approve_rule = not factor and decision == "approve"
    require(start or (decision in ("pause", "approve", "reject") and identity and evidence),
            "Missing decision, identity or evidence")
    archive, history, rules_path = map(Path, (archive, history, rules_path))
    backend = research if factor else lab
    key = "programs" if factor else "trials"
    relative = Path(kind) / "state.json"
    require((archive / relative).is_file(), "No restored registry")
    before = backend.load_state(archive)
    require(all(instant(e["at"]) <= now for e in before["events"]), "Registry clock regressed")
    receipt = dict(section=kind, decision=decision, policy_changed=approve_rule)
    with tempfile.TemporaryDirectory(dir=archive.parent, prefix=".decision-") as temp:
        work = Path(temp)
        staged = work / "archive"
        (staged / kind).mkdir(parents=True)
        shutil.copyfile(archive / relative, staged / relative)
        sources, targets = [], []
        if start:
            raw = env.get("RESEARCH_PROPOSAL", "")
            require(len(raw) <= 16000, "Proposal too large")
            proposal = json.loads(raw)
            require(isinstance(proposal, dict) and {"expression", "filters"} <= proposal.keys(),
                    "Incomplete proposal")
            program = research_review.start_with_card(staged, proposal, actor, now)
            identity = program["id"]
            path, receipt["diagnostic"] = diagnose(program, before, archive, staged, history, now)
            # The restore verifier compares this public subset with the seal
            # even when the subsequent publication job has not started yet.
            registered = research.load_state(staged)
            registered["programs"][-1]["historical"] = research.read_sealed(staged / path)
            research.save_state(staged, registered)
            sources.append(staged / path)
            targets.append(archive / path)
        else:
            require(any(x["id"] == identity for x in before[key]), "Unknown research identity")
            proof = archive / kind / "evidence"
            if proof.is_dir():
                shutil.copytree(proof, staged / kind / "evidence")
            if factor:
                research.owner_action(staged, decision, actor, identity, evidence, now=now)
            else:
                config = work / "rules.json"
                if approve_rule:
                    shutil.copyfile(rules_path, config)
                lab.review(staged, identity, decision, evidence, actor, rules_path=config, now=now)
                if approve_rule:
                    sources.append(config)
                    targets.append(rules_path)

        after = backend.load_state(staged)
        prior = [p for p in before[key] if p["id"] != identity]
        require(prior == [p for p in after[key] if p["id"] != identity] and
                after["events"][:len(before["events"])] == before["events"] and
                len(after["events"]) == len(before["events"]) + (2 if start else 1)
                and after["events"][-1]["actor"] == actor,
                "Unexpected review side effect")
        if approve_rule:
            # The staged config will only be pushed after the cloud verifies this
            # cumulative archive. The registry stays in review until main confirms it.
            from scripts.site_approval import intent
            proof = intent(config,after,identity)
            rel = Path("lab/approvals")/(lab.digest(proof)+".json")
            research.sealed(staged / rel,proof)
            if (archive / rel).exists():
                require(research.read_sealed(archive/rel)==proof,"Approval proof conflict")
            else:
                sources.append(staged / rel)
                targets.append(archive / rel)
            if prepare_lab:
                receipt.update(policy_changed=False, awaiting_commit=True)
        if not (prepare_lab and approve_rule):
            sources.append(staged / relative)
            targets.append(archive / relative)
        for target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
        install(sources, targets, work)
    return {**receipt, "id": identity}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("section", choices=["research", "lab"])
    parser.add_argument("--prepare-lab",action="store_true")
    args = parser.parse_args()
    if args.section=="lab" and os.environ.get("DECISION")=="approve" and os.environ.get("GITHUB_ACTIONS")=="true":
        require(args.prepare_lab, "Cloud approval must be backed up before pushing the policy")
    result = apply(args.section, prepare_lab=args.prepare_lab)
    print("Manual decision recorded:", json.dumps(result))


if __name__ == "__main__":
    main()
