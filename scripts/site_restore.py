"""Restore the newest complete cumulative backup over the checked-out seeds.

The source of truth for minimum coverage is the pinned gh-pages checkout.
A red workflow can have saved a valid, newer settlement. Never filter on its
conclusion. Work only in staging until both private and public checks pass.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
import zipfile
import zlib

from screener import factor_research as research, research_lab as lab
from screener.daily_bars import price_rows
from screener.tracking import ARCHIVE_DIR, instant, read_archives
from scripts import oversold_forward, site_evolution, site_seal, site_tracking as site
from scripts.verify_tracking_delivery import require, verify_candidates

NAME = "screening-archive"
LIMIT = 3
HOLD = "restore_hold.json"
MAX_ZIP = 512 * 1024 * 1024
MAX_MEMBERS = 50000
BAD = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
       EOFError, OverflowError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile, zlib.error)


def catalog(items):
    pool = []
    for item in items:
        run = item.get("workflow_run") or {}
        if (item.get("name") == NAME and item.get("expired") is False
                and run.get("head_branch") == "main" and run.get("repository_id")
                and run["repository_id"] == run.get("head_repository_id")
                and type(item.get("id")) is int and item["id"] > 0):
            pool.append(item)
    pool.sort(key=lambda a: (instant(a["created_at"]), a["id"]), reverse=True)
    return pool


def recent(repository):
    raw = subprocess.check_output(
        ["gh", "api", f"repos/{repository}/actions/artifacts?name={NAME}&per_page=100"],
        timeout=30)
    pool = catalog(json.loads(raw)["artifacts"])
    require(pool, "No unexpired main-branch cumulative backup")
    return pool[:LIMIT]


def prunable(items, protected, saved):
    """Never prune from a partial view in which our own upload is not first."""
    require(type(saved) is int and saved > 0 and type(protected) is list and
            all(type(n) is int and n > 0 for n in protected), "Invalid backup IDs")
    usable = [a["id"] for a in catalog(items) if a["id"] not in protected]
    return usable[LIMIT:] if usable and usable[0] == saved else []


def download(repository, item, target):
    # Use the artifact ID, not the run ID: reruns may contain multiple artifacts.
    with target.open("wb") as dst:
        subprocess.run(["gh", "api", f"repos/{repository}/actions/artifacts/{item['id']}/zip"],
                       stdout=dst, stderr=subprocess.PIPE, timeout=90, check=True)


def retry(action, wait):
    for attempt in range(2):
        try:
            return action()
        except (OSError, subprocess.SubprocessError, ValueError):
            if attempt:
                raise
            wait(2)


def unpack(path, destination):
    with zipfile.ZipFile(path) as package:
        members = package.infolist()
        require(0 < len(members) <= MAX_MEMBERS and
                sum(f.file_size for f in members) <= 6 * MAX_ZIP, "Invalid backup dimensions")
        seen = set()
        for member in members:
            name = member.filename
            require(name == member.orig_filename and "\\" not in name
                    and all(part not in ("", ".", "..") for part in name.split("/"))
                    and re.fullmatch(r"[\w./-]+\.json", name)
                    and stat.S_IFMT(member.external_attr >> 16) in (0, stat.S_IFREG)
                    and member.file_size <= MAX_ZIP // 4
                    and name.casefold() not in seen, "Unexpected backup path")
            seen.add(name.casefold())
            target = destination / name
            target.parent.mkdir(exist_ok=True, parents=True)
            with package.open(member) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)


def fetch(repository, item, work, get, wait):
    size, digest = item["size_in_bytes"], item["digest"]
    require(type(size) is int and 0 < size <= MAX_ZIP
            and re.fullmatch(r"sha256:[0-9a-f]{64}", digest), "Invalid artifact metadata")
    path = work / "bundle.zip"

    def attempt():
        get(repository, item, path)
        require(path.stat().st_size == size, "Short download")
        with path.open("rb") as f:
            require("sha256:" + hashlib.file_digest(f, "sha256").hexdigest() == digest,
                    "Artifact digest mismatch")

    retry(attempt, wait)
    unpack(path, work / "source")


def inventory(directory):
    """Enforce the same limits before upload as on a cold start."""
    require(directory.is_dir() and not directory.is_symlink(), "Invalid backup root")
    expected, seen, total = {}, set(), 0
    for f in directory.rglob("*"):
        require(not f.is_symlink(), "Unexpected backup link")
        if f.is_dir():
            continue
        key = f.relative_to(directory).as_posix()
        require(f.is_file() and re.fullmatch(r"[\w./-]+\.json", key) and
                all(not part.startswith(".") for part in key.split("/")) and
                key.casefold() not in seen and f.stat().st_size <= MAX_ZIP//4, "Unexpected backup file")
        seen.add(key.casefold())
        total += f.stat().st_size
        require(total <= 6*MAX_ZIP and len(seen) <= MAX_MEMBERS, "Backup exceeds restore capacity")
        with f.open("rb") as stream:
            expected[key] = hashlib.file_digest(stream,"sha256").hexdigest()
    require(expected, "Empty backup")
    return expected


def preflight_upload(directory):
    """Check the existing restore ceiling before an oversized artifact can hide its predecessor.

    All four uploaders use per-entry ZIP deflate level 9. Budget filenames, local and
    central headers, stream descriptors and a small margin for encoder differences.
    Skip compression if even a conservative uncompressed estimate easily fits.
    The actual artifact must separately pass the size, digest and content checks.
    """
    directory = Path(directory)
    files = inventory(directory)
    raw = sum((directory / name).stat().st_size for name in files)
    headers = 1024 + sum(256 + 2 * len(name.encode("utf8")) for name in files)
    if headers + raw + (raw + 99) // 100 <= MAX_ZIP:
        return
    size = 0
    for name, expected in files.items():
        compressor = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
        checksum = hashlib.sha256()
        with (directory / name).open("rb") as src:
            while chunk := src.read(1024 * 1024):
                size += len(compressor.compress(chunk))
                checksum.update(chunk)
        size += len(compressor.flush())
        require(checksum.hexdigest() == expected, "Backup changed during upload sizing")
        require(headers + size + (size + 99) // 100 <= MAX_ZIP,
                "Estimated ZIP exceeds safe restore capacity. Keep the previous backup and review storage.")
    print("ZIP preflight passed", len(files), "files, compressed payload", size, "bytes")


def capacity(directory, files, zipped):
    """Show restore headroom before an actual limit is reached. Never discard data."""
    sizes = [(Path(directory)/name).stat().st_size for name in files]
    units = 1024**2
    metrics = {"压缩包":(zipped,MAX_ZIP),"解压后":(sum(sizes),6*MAX_ZIP),
               "最大文件":(max(sizes,default=0),MAX_ZIP//4),"文件数":(len(sizes),MAX_MEMBERS)}
    fraction = max(n/limit for n,limit in metrics.values())
    summary = " · ".join(f"{k} {n}/{cap}" if k=="文件数" else f"{k} {n/units:.1f}/{cap/units:g} MiB"
                         for k,(n,cap) in metrics.items())
    message = f"恢复容量占用最高 {fraction:.1%}。"+summary+"。"
    # Informational only. A warning does not change retention or restore limits.
    if fraction >= .8:
        message += "请提前规划归档分卷，保留完整历史。"
        print("::warning::"+message)
    else:
        print(message)
    return message


def verify_upload(repository, identifier, digest, run_id, *, archive=ARCHIVE_DIR,
                  get=download, wait=time.sleep):
    """Read back this specific upload, including every private ledger, before publishing."""
    require(type(identifier) is int and identifier > 0 and type(run_id) is int and run_id > 0 and
            isinstance(digest,str) and re.fullmatch(r"(?:sha256:)?[a-fA-F0-9]{64}",digest),
            "Missing upload receipt")
    wanted = "sha256:"+digest.split(":")[-1].lower()
    expected = inventory(Path(archive))

    def metadata():
        response = subprocess.check_output(
            ["gh", "api", f"repos/{repository}/actions/artifacts/{identifier}"], timeout=30)
        item = json.loads(response)
        require(catalog([item]) == [item] and item["id"] == identifier and
                item["workflow_run"].get("id") == run_id and item.get("digest") == wanted,
                "Unverified archive identity")
        return item

    item = retry(metadata, wait)
    with tempfile.TemporaryDirectory(prefix="archive-readback-") as tmp:
        work = Path(tmp)
        fetch(repository,item,work,get,wait)
        require(expected == inventory(work/"source"), "Incomplete or changed uploaded inventory")
    print(f"Verified cumulative archive {identifier}, {len(expected)} files, {wanted}")
    usage = capacity(archive, expected, item["size_in_bytes"])
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a",encoding="utf-8") as out:
            print(f"已重新下载备份 {identifier}，逐一核对 {len(expected)} 个文件，内容完整。",file=out)
            print(usage,file=out)
    return len(expected)


def records_at(folder):
    records = read_archives(folder)
    indexed = {r["id"]: r for r in records}
    require(len(indexed) == len(records) and set(indexed) ==
            {f.stem for f in (folder / "snapshots").glob("*.json")}, "Duplicate or missing snapshot")
    now = datetime.now(timezone.utc)
    for key, record in indexed.items():
        require(re.fullmatch(r"[0-9a-f]{24}", key)
                and instant(record["frozen_at"]) <= now
                and site.load(folder / "snapshots" / (key + ".json"))["id"] == key,
                "Invalid snapshot name or time")
    return indexed


def checked_programs(public, state, key):
    require(state["policy_hash"] == public["policy_hash"]
            and state["events"][:len(public["events"])] == public["events"],
            "Research policy or event history changed")
    private = {p["id"]: p for p in state[key]}
    changed = {e.get("trial_id" if key == "trials" else "program_id")
               for e in state["events"][len(public["events"]):]}
    for p in public[key]:
        item = private[p["id"]]
        require(item["definition_hash"] == p["definition_hash"]
                and item["assessments"][:len(p["assessments"])] == p["assessments"]
                and item["last_checkpoint"] >= p["last_checkpoint"]
                and (item["status"] == p["status"] or item["id"] in changed),
                "Research definitions, status or assessments rolled back")
    return private


def check_studies(source, previous, records):
    # Read existing sealed evidence only. Never run a search or refresh a quote.
    public = site.load(previous / "lab.json")
    require((source / "lab/state.json").is_file(), "Missing lab state")
    state = lab.load_state(source)
    trials = checked_programs(public, state, "trials")
    from scripts.site_approval import confirmations
    confirmations(source,state)
    root = source / "lab"
    runs = records_at(root)
    require(set(state["processed_sources"].values()) == set(runs), "Incomplete lab history")
    for src, rid in state["processed_sources"].items():
        require(src in records and runs[rid]["payload"]["lab"]["source_id"] == src,
                "Broken lab mother / child reference")
    for row in public["observations"]:
        snap = runs[row["snapshot_id"]]
        require(snap["frozen_at"] == row["frozen_at"] and any(
            p["trial_id"] == row["trial_id"] and p["definition_hash"] == row["definition_hash"]
            for p in snap["payload"]["lab"]["trials"]), "Missing lab observation")
    for trial in trials.values():
        for a in trial["assessments"]:
            evidence = site.load(root / "evidence" / (a["hash"] + ".json"))
            require(evidence["assessment"] == a and lab.digest(evidence["cohorts"]) == a["cohort_hash"]
                    and lab.digest({k:v for k,v in a.items() if k != "hash"}) == a["hash"],
                    "Changed lab evidence")

    public = site.load(previous / "research.json")
    from scripts.site_price_audit import verify_study
    verify_study(public["observations"],source/"research",research.policy()["cost_bps"])
    require((source / "research/state.json").is_file(), "Missing factor state")
    state = research.load_state(source)
    programs = checked_programs(public, state, "programs")
    require(state["searches"][:len(public["searches"])] == public["searches"]
            and all(state["universes"].get(u["market"]) == u for u in public["universes"]),
            "Factor history or fixed universe changed")
    root = source / "research"
    runs = records_at(root / "runs")
    require({i["run_id"] for i in state["inputs"].values()} == set(runs), "Lost research run")
    for key, p in state["inputs"].items():
        run = runs[p["run_id"]]["payload"]["research"]
        frame = research.read_sealed(root / "inputs" / (key + ".json"))
        require(key == frame["id"] == run["input_id"]
                and lab.digest(frame) == p["hash"] == run["input_hash"], "Broken factor input")
    for p in programs.values():
        if "historical" in p:
            require(research.read_sealed(root / "diagnostics" / (p["id"] + ".json"))
                    == p["historical"], "Missing historical evidence")
        for a in p["assessments"]:
            evidence = research.read_sealed(root / "evidence" / (a["hash"] + ".json"))
            require(lab.digest(evidence) == a["hash"] and evidence["definition_hash"] == p["definition_hash"],
                    "Changed factor evidence")
    for s in state["searches"]:
        proof = research.read_sealed(root / "searches" / (s["hash"] + ".json"))
        require(proof["search"] == s and lab.digest(proof["cohorts"]) == s["cohort_hash"],
                "Missing factor search history")
    for row in public["observations"]:
        require(state["inputs"][row["input_id"]]["run_id"] == row["snapshot_id"]
                and runs[row["snapshot_id"]]["frozen_at"] == row["frozen_at"], "Lost research observation")
        if (row["due"] and row["benchmark_pct"] is not None
                and all(row[k]["complete"] for k in ("branch", "parent", "pool"))):
            ident = f"{row['trial_id']}_{row['entry_date']}.json"
            actual = research.read_sealed(root / "settled" / ident)
            require(all(actual[k] == v for k, v in row.items()), "Changed settled research")
    for item in public.get("model_research", {}).get("calls", []):
        prefix = root / "ai_requests" / item["id"]
        request = research.read_sealed(prefix.with_suffix(".request.json"))
        require(lab.digest(request) == item["id"], "Lost proposal request")
        if item["status"] != "interrupted":
            result = research.read_sealed(prefix.with_suffix(".result.json"))
            require(result["request_hash"] == item["id"] and item["status"] == result["status"],
                    "Lost proposal result")

    public = site.load(previous / "long_research.json")
    root = source / "long_study"
    definition = research.read_sealed(root / "definition.json")
    require(lab.digest(definition) == public["definition_hash"], "Changed long study")
    runs = records_at(root)
    for row in public["cohorts"]:
        r = runs[row["id"]]
        require(r["payload"]["definition_hash"] == public["definition_hash"]
                and r["frozen_at"] == row["frozen_at"] and r["payload"]["market"] == row["market"],
                "Long study rolled back")
        if (row["due"] and row["benchmark_pct"] is not None and row["stress"]["complete"]
                and all(b["complete"] for b in row["baskets"].values())):
            require(research.read_sealed(root / "settled" / (row["id"] + ".json")) == row,
                    "Changed long settlement")


def check_evolution(source, previous, records):
    if (previous / site_evolution.FILE).is_file():
        require((source / site_evolution.STATE).is_file(), "Evolution state missing")
    state = site_evolution.check_backup(source, previous)
    if any(book["decisions"] for book in state["books"].values()):
        check_evolution_sources(state, records, source)


def check_evolution_sources(state, records, source):
    """A valid formula alone cannot prove a real scan existed on this market."""
    from scripts.site_market import accepted
    order = {k:i for i,k in enumerate(records)}
    for m,book in state["books"].items():
        last = -1
        for d in book["decisions"]:
            record = records.get(d["source"])
            require(record and record["complete_candidates"] and record["provenance"]=="prospective"
                    and m in accepted(record) and order[d["source"]]>last,
                    "Missing, repeated or ineligible paper source")
            frame = research.read_sealed(source/"research/inputs"/(d["input"]+".json"))
            require(instant(record["frozen_at"])<=instant(frame["frozen_at"])<=instant(d["at"]),
                    "Paper input predates real scan")
            last = order[d["source"]]


def validate(source, previous, *, audit=None):
    inventory(source)
    public = site.load(previous / "tracking.json")
    records = records_at(source)
    published = public["archives"]
    require([p["id"] for p in published] == list(records)[:len(published)] and published,
            "Missing, reordered or retroactive snapshot")
    for p in published:
        record = records[p["id"]]
        require(p["generated_at"] == record["payload"]["generated_at"]
                and p["candidate_count"] == sum(len(s["hits"]) for s in record["payload"]["strategies"])
                and p["complete_candidates"] == record["complete_candidates"],
                "Published candidate count or clock changed")
    # Newer snapshots can predate a failed deploy. Keep this whole
    # cumulative suffix. Never splice records from different backup versions.
    for r in list(records.values())[len(published):]:
        require(r["provenance"] == "prospective" and r["complete_candidates"]
                and instant(r["payload"]["generated_at"]) <= instant(r["frozen_at"]),
                "Invalid unpublished snapshot")
    current = site.load(previous / "screener_results.json")
    require(current["archive_id"] == published[-1]["id"], "Public archive mismatch")
    verify_candidates(records[current["archive_id"]], current)
    baseline = site_seal.baseline(source, public, list(records.values()), datetime.now(timezone.utc))
    if audit is not None:
        audit["settlement_pending"] = (baseline["evaluations"] != public["evaluations"] or
                                       baseline.get("settled_through") != public.get("settled_through"))
    # A failed publish may leave newer settled trials in this private archive.
    # Replay their receipts too, even when the pinned site still has older gaps.
    from scripts.site_price_audit import verify_study
    pending_studies = []
    for f in source.rglob("*.json"):
        if f == source / site_seal.FILE:
            continue  # Checked above against both the published report and the original archive.
        if f.parent.name == "snapshots":
            require(f.parent.parent in (source, source / "lab", source / "research/runs",
                                        source / "long_study"), "Unexpected snapshot directory")
            continue
        obj = site.load(f)
        require(isinstance(obj, dict), "Unexpected archive record")
        if f.name == HOLD:
            require(type(obj["artifact_ids"]) is list and
                    all(type(x) is int and x > 0 for x in obj["artifact_ids"]),
                    "Invalid retention history")
        if f.name in ("fetch_attempts.json", "_fetch_attempts.json"):
            for stamp in obj.values():
                instant(stamp)
        elif f.parent.name in ("prices", "chart_prices"):
            if not f.is_relative_to(source / "long_study"):
                require(isinstance(obj.get("code"), str) and obj["code"].startswith(("US.", "HK.")),
                        "Unidentified price cache")
            price_rows(obj["bars"])
            require(all(len(row) >= 6 and all(type(v) in (int, float) and math.isfinite(v)
                         for v in row[:6]) for row in obj["bars"]), "Malformed bar")
        elif "payload" in obj and "hash" in obj:
            require(lab.digest(obj["payload"]) == obj["hash"], "Invalid sealed evidence")
            if f.parent==source/"research/settled":
                pending_studies.append(obj["payload"])
        if f.parent==source/"research/settled":
            require("payload" in obj and "hash" in obj, "Unsealed research settlement")
    verify_study(pending_studies,source/"research",research.policy()["cost_bps"])
    check_studies(source, previous, records)
    if (previous / oversold_forward.FILE).is_file():
        require((source / oversold_forward.STATE).is_file(), "Forward history missing")
    oversold_forward.load_state(source, previous, list(records.values()))
    check_evolution(source, previous, records)
    return len(records), len(published)


def guard_against_loss(newer, selected, public=None):
    """Refuse a fallback which would discard an identifiable private record.

    The failed archive may have a bad chart, yet also hold an unpublished
    snapshot, a review, or a forward record saved before a deploy failure.
    """
    require(newer.is_dir(), "Cannot prove that a newer backup is redundant")
    site_seal.guard(newer, selected, public)
    for f in newer.rglob("*.json"):
        relative = f.relative_to(newer)
        if relative == site_seal.FILE:
            continue
        if (f.parent.name in ("prices", "chart_prices") or f.name in ("fetch_attempts.json", HOLD)
                or relative==Path("hk_master.json")):
            continue
        target = selected / relative
        if not target.exists():
            raise ValueError("Fallback would remove a private evidence file")
        if relative.parts[0] in ("snapshots", "research", "lab", "long_study") and f.name != "state.json":
            continue
        try:
            before = site.load(f)
        except ValueError:
            raise ValueError("Cannot rule out lost unpublished evidence in damaged ledger") from None
        if f.name == "state.json" and relative.parts[0] in ("lab", "research"):
            after = site.load(target)
            for k in ("events", "searches"):
                require(after.get(k, [])[:len(before.get(k, []))] == before.get(k, []),
                        "Fallback would lose a research decision")
            for k in ("inputs", "processed_sources"):
                require(all(after.get(k, {}).get(key) == v for key, v in before.get(k, {}).items()),
                        "Fallback would remove research registrations")
            for k in ("programs", "trials"):
                programs = {p["id"]: p for p in after.get(k, [])}
                for p in before.get(k, []):
                    q = programs[p["id"]]
                    require(q["definition_hash"] == p["definition_hash"]
                            and q["last_checkpoint"] >= p["last_checkpoint"],
                            "Fallback would remove a research checkpoint")
        elif relative == oversold_forward.STATE:
            old, new = before.get("body"), site.load(target)["body"]
            if not isinstance(old, dict):
                continue
            from scripts.oversold_marks import preserve_marks
            preserve_marks(old,new)
            for k in ("signals", "attempts", "observations"):
                require(new[k][:len(old.get(k, []))] == old.get(k, []), "Fallback loses a forward record")
            for k in ("opens", "prices"):
                require(all(new[k].get(key) == v for key, v in old.get(k, {}).items()),
                        "Fallback loses a forward price")
        elif relative == site_evolution.STATE:
            if "state" in before:
                site_evolution.ensure_prefix(before["state"], site.load(target)["state"])
        elif relative.parts[0] not in ("snapshots", "research", "lab", "long_study"):
            require(before == site.load(target), "Newer independent ledger differs")


def install(staged, destination, work):
    """Replace two trees on the same filesystem, restoring both on failure."""
    changes = []
    try:
        for i, (src, dst) in enumerate(zip(staged, destination)):
            backup = work / f"original-{i}"
            if dst.exists():
                dst.replace(backup)
            changes.append((dst, backup))
            src.replace(dst)
    except BaseException:
        for i, (dst, backup) in reversed(list(enumerate(changes))):
            if dst.exists():
                dst.replace(work / f"rollback-{i}")
            if backup.exists():
                backup.replace(dst)
        raise


def recover(repository, items, *, archive=ARCHIVE_DIR, previous=site.PREVIOUS,
            data=site.DATA, get=download, wait=time.sleep):
    archive, previous, data = map(Path, (archive, previous, data))
    archive.parent.mkdir(parents=True, exist_ok=True)
    data.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".restore-", dir=archive.parent) as temp:
        root, rejected = Path(temp), []
        for i, item in enumerate(items[:LIMIT]):
            attempt = root / str(i)
            attempt.mkdir()
            source = attempt / "source"
            output = attempt / "archive", attempt / "data"
            try:
                fetch(repository, item, attempt, get, wait)
            except BAD as exc:
                # A failed fetch cannot establish that the newest private suffix
                # has already been published. Forking an older ledger would hide
                # future recoveries of this upload behind a newer artifact ID.
                raise ValueError(f"No safe restore. Cannot inspect backup {item['id']} "
                                 f"({type(exc).__name__}). Retry without advancing the ledger.") from None
            try:
                audit = {}
                count, published = validate(source, previous, audit=audit)
                for target, staged in zip((archive, data), output):
                    if target.is_dir():
                        shutil.copytree(target, staged)
                site.restore(source, output[0], previous, output[1])
                # All private records must be carried, even those unknown to the
                # original manual restore path (e.g. charts and adaptive studies).
                def contents(path):
                    return {f.relative_to(path) for f in path.rglob("*.json") if f != path / HOLD}
                require(contents(output[0]) == contents(source),
                        "Restore would mix two cumulative versions")
                for failed in rejected:
                    guard_against_loss(failed, source, site.load(previous / "tracking.json"))
            except BAD as exc:
                # Never expose provider responses, raw prices or runner credentials.
                print(f"::warning::Backup {item['id']} rejected ({type(exc).__name__}).")
                rejected.append(source)
                continue
            # Only inspected and superseded evidence may be bypassed. Preserve
            # such archives for inspection even after a later successful upload.
            hold = output[0] / HOLD
            ids = set(site.load(hold)["artifact_ids"] if hold.exists() else [])
            if (archive / HOLD).exists():
                ids.update(site.load(archive / HOLD)["artifact_ids"])
            ids.update(row["id"] for row in items[:i])
            require(all(type(value) is int and value > 0 for value in ids), "Invalid restore hold")
            if ids:
                hold.write_text(json.dumps({"artifact_ids": sorted(ids)}) + "\n", encoding="utf-8")
                print("::warning::Keep rejected backups for inspection before expiry:", sorted(ids))
            install(output, (archive, data), root)
            return {"artifact_id": item["id"], "fallback": bool(i), "snapshots": count,
                    "published": published, "protected_ids": sorted(ids), **audit}
    raise ValueError("No safe cumulative backup. Check retained artifacts and pinned publication.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, default=site.PREVIOUS)
    parser.add_argument("--archive", type=Path, default=ARCHIVE_DIR)
    parser.add_argument("--data", type=Path, default=site.DATA)
    parser.add_argument("--verify-upload", action="store_true")
    parser.add_argument("--preflight-upload", action="store_true")
    args = parser.parse_args()
    if args.preflight_upload:
        require(not args.verify_upload, "Choose one upload check")
        preflight_upload(args.archive)
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    if args.verify_upload:
        verify_upload(repo, int(os.environ["SAVED_ID"]), os.environ["SAVED_DIGEST"],
                      int(os.environ["GITHUB_RUN_ID"]), archive=args.archive)
        return
    choices = retry(lambda: recent(repo), time.sleep)
    result = recover(repo, choices, archive=args.archive, previous=args.previous, data=args.data)
    from scripts.site_approval import reconcile
    reconcile(args.archive)
    print("Cumulative archive restored:", json.dumps(result))
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as out:
            print(f"恢复备份 {result['artifact_id']}，与已公开的 {result['published']} 份名单匹配。"
                  f"另保留 {result['snapshots'] - result['published']} 份尚未公开的名单。", file=out)
            if result["protected_ids"]:
                print(f"仍需在自动过期前核验的备份编号 {result['protected_ids']}。", file=out)
    if "GITHUB_OUTPUT" in os.environ:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as out:
            for key, value in result.items():
                print(f"{key}={json.dumps(value)}", file=out)


if __name__ == "__main__":
    main()
