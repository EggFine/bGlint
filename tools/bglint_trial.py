"""Create a voluntary, allowlisted local trial record or summarize reviewed records offline."""

import argparse
from collections import Counter, defaultdict
from statistics import median
from datetime import datetime, date, timezone
import json
from pathlib import Path
import re
import secrets

REASONS = (
    "none",
    "install",
    "inputs",
    "batch",
    "blender",
    "layout",
    "shaders",
    "quality",
    "performance",
    "licensing",
    "workflow",
    "other",
)
OUTCOMES = ("used", "failed", "abandoned")
FIELDS = set(
    "schema version consent team event day outcome obstacle new_batch voluntary materials baked reused guarded radial".split()
)


DETAILS = {
    "first_result_minutes",
    "manual_fallbacks",
    "import_failures",
    "baseline_event",
    "different_inputs",
}


def today():
    return datetime.now(timezone.utc).date()


def validate(d):
    if (
        not isinstance(d, dict)
        or d.get("schema") not in ("bglint-trial-1", "bglint-trial-2")
        or set(d) != (FIELDS if d["schema"] == "bglint-trial-1" else FIELDS | DETAILS)
        or d["consent"] is not True
    ):
        raise ValueError("Unknown fields, format or consent")
    if not re.fullmatch(r"2\.\d{1,3}\.\d{1,3}", d["version"]):
        raise ValueError("Expected 2.x.y")
    if not all(re.fullmatch("[0-9a-f]{32}", d[k]) for k in ("team", "event")):
        raise ValueError("Invalid random token")
    day = date.fromisoformat(d["day"])
    if day > today() or day.isoformat() != d["day"]:
        raise ValueError("Invalid date")
    if d["outcome"] not in OUTCOMES or d["obstacle"] not in REASONS:
        raise ValueError("Unknown outcome or cause")
    if d["outcome"] != "used" and d["obstacle"] == "none":
        raise ValueError("Provide a reason for failure or abandonment")
    if any(type(d[k]) is not bool for k in ("new_batch", "voluntary")):
        raise ValueError("Expected explicit flags")
    if any(
        type(d[k]) is not int or not 0 <= d[k] <= 1000000
        for k in ("materials", "reused", "baked", "guarded", "radial")
    ):
        raise ValueError("Invalid counts")
    if not (d["baked"] + d["reused"] == d["materials"] >= d["guarded"] >= d["radial"]):
        raise ValueError("Inconsistent counts")
    if d["outcome"] == "used" and not d["materials"]:
        raise ValueError("Successful use requires a batch report")
    if d["schema"] == "bglint-trial-2":
        for k in ("first_result_minutes", "manual_fallbacks", "import_failures"):
            v = d[k]
            if v is not None and (type(v) is not int or not 0 <= v <= 1000000):
                raise ValueError("Invalid measurement")
        if d["first_result_minutes"] is not None and (
            d["outcome"] != "used" or d["new_batch"]
        ):
            raise ValueError(
                "Only measure time to first use on the first successful batch"
            )
        if (d["manual_fallbacks"] or 0) > d["materials"]:
            raise ValueError("More fallback materials than exported materials")
        if d["voluntary"] and not d["new_batch"]:
            raise ValueError("Voluntary applies to follow-up use")
        if type(d["different_inputs"]) is not bool:
            raise ValueError("Invalid batch comparison")
        if d["new_batch"]:
            if (
                not re.fullmatch("[a-f0-9]{32}", d["baseline_event"] or "")
                or d["baseline_event"] == d["event"]
            ):
                raise ValueError("A follow-up needs the original event")
            if d["outcome"] == "used" and not d["different_inputs"]:
                raise ValueError(
                    "A second successful batch must include different inputs"
                )
        elif d["baseline_event"] is not None or d["different_inputs"]:
            raise ValueError("Unexpected comparison on an initial record")
    return d


def load(path):
    if path.stat().st_size > 4096:
        raise ValueError("Record too large")
    return validate(json.loads(path.read_bytes()))


def material_pairs(jobs):
    # Input digests are used only on the participant's machine. A rename,
    # compiler change or different sampler alone must never count as reuse.
    pairs = set()
    for job in jobs:
        pair = tuple(job["inputs"][k]["sha256"] for k in ("normal", "roughness"))
        if any(not re.fullmatch("[0-9a-f]{64}", v) for v in pair):
            raise ValueError("Invalid input identity")
        pairs.add(pair)
    return pairs


def export(args):
    previous = load(args.previous) if args.previous else None
    if args.new_batch and (
        not previous or previous["outcome"] != "used" or previous["new_batch"]
    ):
        raise ValueError("Use --previous with the first successful record")
    if args.baseline_report and not args.new_batch:
        raise ValueError("Only compare reports for a new batch")
    if not args.consent:
        raise ValueError("Review the fields first, then use --consent to save locally")
    jobs = []
    if args.report:
        raw = json.loads(args.report.read_bytes())
        if raw["schema"] != 1 or not isinstance(raw["jobs"], list):
            raise ValueError("Expected a batch report")
        jobs = raw["jobs"]
    if any(j["source"] not in ("bake", "cache", "previous", "reuse") for j in jobs):
        raise ValueError("Unknown batch origin")
    different = False
    if args.new_batch and args.outcome == "used":
        if not args.baseline_report:
            raise ValueError(
                "Use --baseline-report to compare different inputs locally"
            )
        initial = json.loads(args.baseline_report.read_bytes())
        if initial["schema"] != 1 or len(initial["jobs"]) != previous["materials"]:
            raise ValueError("Inconsistent initial report")
        different = bool(material_pairs(jobs) - material_pairs(initial["jobs"]))
    baked = sum(j["source"] == "bake" for j in jobs)
    guarded = [j for j in jobs if j["options"]["method"] == "guarded"]
    # Construct from constants and counts only. Never pass through any paths, hashes or user strings.
    d = validate(
        dict(
            schema="bglint-trial-2",
            first_result_minutes=args.first_result_minutes,
            manual_fallbacks=args.manual_fallbacks,
            import_failures=args.import_failures,
            baseline_event=previous["event"] if args.new_batch else None,
            different_inputs=different,
            version=args.version,
            consent=True,
            team=previous["team"] if previous else secrets.token_hex(16),
            event=secrets.token_hex(16),
            day=today().isoformat(),
            outcome=args.outcome,
            obstacle=args.obstacle,
            new_batch=args.new_batch,
            voluntary=args.voluntary,
            materials=len(jobs),
            baked=baked,
            reused=len(jobs) - baked,
            guarded=len(guarded),
            radial=sum(j["bake"]["layout"] == "radial-xyz-peak-v1" for j in guarded),
        )
    )
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
        f.write("\n")
    print("Saved locally. Review before sharing. Nothing was transmitted.")


def summarize(records, verified):
    """An operator independently verifies one pseudonym per external team with permission."""
    events = set()
    teams = defaultdict(list)
    reasons = Counter()
    affected = defaultdict(set)
    first_times = []
    fallbacks = []
    failures = []
    outcomes = Counter()
    for d in records:
        validate(d)
        if d["event"] in events:
            raise ValueError("Duplicate event")
        events.add(d["event"])
        if d["team"] not in verified:
            continue
        teams[d["team"]].append(d)
        outcomes[d["outcome"]] += 1
        if d["obstacle"] != "none":
            reasons[d["obstacle"]] += 1
            affected[d["obstacle"]].add(d["team"])
        if d.get("manual_fallbacks") is not None:
            fallbacks.append(d["manual_fallbacks"])
        if d.get("import_failures") is not None:
            failures.append(d["import_failures"])
    returning = 0
    confirmed = 0
    matured = 0
    used = 0
    for history in teams.values():
        days = [
            date.fromisoformat(d["day"])
            for d in history
            if d["outcome"] == "used" and not d["new_batch"]
        ]
        if not days:
            continue
        used += 1
        first_day = min(days)
        matured += (today() - first_day).days >= 14
        anchors = [
            d
            for d in history
            if d["outcome"] == "used"
            and not d["new_batch"]
            and date.fromisoformat(d["day"]) == first_day
        ]
        times = [
            d["first_result_minutes"]
            for d in anchors
            if d.get("first_result_minutes") is not None
        ]
        if len(times) == 1:
            first_times.append(times[0])
        confirmed += any(
            d.get("different_inputs")
            and d["outcome"] == "used"
            and d["voluntary"]
            and d["baseline_event"] in {a["event"] for a in anchors}
            and (date.fromisoformat(d["day"]) - first_day).days >= 14
            for d in history
        )
        returning += any(
            d["outcome"] == "used"
            and d["new_batch"]
            and d["voluntary"]
            and (date.fromisoformat(d["day"]) - min(days)).days >= 14
            for d in history
        )
    return dict(
        reviewed_teams=len(teams),
        first_batch_users=used,
        voluntary_returning=returning,
        unverified_events=len(events) - sum(outcomes.values()),
        outcomes=dict(outcomes),
        obstacles=dict(reasons.most_common()),
        affected_teams=dict(
            Counter({k: len(v) for k, v in affected.items()}).most_common()
        ),
        first_result_minutes_median=median(first_times) if first_times else None,
        first_result_teams=len(first_times),
        manual_fallbacks=sum(fallbacks) if fallbacks else None,
        fallback_reports=len(fallbacks),
        import_failures=sum(failures) if failures else None,
        import_reports=len(failures),
        teams_observed_14_days=matured,
        confirmed_different_returns=confirmed,
        target_met=used >= 3 and confirmed >= 2,
    )


def reviewed_teams(path):
    ids = path.read_text(encoding="utf-8").splitlines() if path else []
    if len(ids) != len(set(ids)) or any(
        not re.fullmatch("[0-9a-f]{32}", x) for x in ids
    ):
        raise ValueError("Expected unique team tokens")
    return set(ids)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="action", required=True)
    e = actions.add_parser("export")
    e.add_argument("out", type=Path)
    e.add_argument("--version", required=True)
    e.add_argument("--report", type=Path)
    e.add_argument("--previous", type=Path)
    e.add_argument(
        "--baseline-report",
        type=Path,
        help="First batch report for local input comparison",
    )
    e.add_argument(
        "--first-result-minutes", type=int, help="Minutes until first usable import"
    )
    e.add_argument(
        "--manual-fallbacks",
        type=int,
        help="Number of materials manually returned to single",
    )
    e.add_argument(
        "--import-failures", type=int, help="Failed import attempts during this event"
    )
    e.add_argument("--outcome", choices=OUTCOMES, required=True)
    e.add_argument("--obstacle", choices=REASONS, default="none")
    e.add_argument(
        "--new-batch", action="store_true", help="Separate material set, not a rebuild"
    )
    e.add_argument(
        "--voluntary", action="store_true", help="Follow-up initiated by this team"
    )
    e.add_argument(
        "--consent",
        action="store_true",
        help="Allow local export of the documented fields",
    )
    s = actions.add_parser("summary")
    s.add_argument("records", nargs="*", type=Path)
    s.add_argument(
        "--reviewed",
        type=Path,
        help="Owner-reviewed independent team tokens, one per line",
    )
    args = p.parse_args()
    try:
        if args.action == "export":
            export(args)
        else:
            ids = reviewed_teams(args.reviewed)
            print(json.dumps(summarize(map(load, args.records), ids), indent=2))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        p.error(str(error))


if __name__ == "__main__":
    main()
