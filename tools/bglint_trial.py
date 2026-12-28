"""Create a voluntary, allowlisted local trial record or summarize reviewed records offline."""

import argparse
from collections import Counter, defaultdict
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


def today():
    return datetime.now(timezone.utc).date()


def validate(d):
    if (
        not isinstance(d, dict)
        or set(d) != FIELDS
        or d["schema"] != "bglint-trial-1"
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
    return d


def load(path):
    if path.stat().st_size > 4096:
        raise ValueError("Record too large")
    return validate(json.loads(path.read_bytes()))


def export(args):
    previous = load(args.previous) if args.previous else None
    if args.new_batch and not previous:
        raise ValueError("Use --previous for a follow-up")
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
    baked = sum(j["source"] == "bake" for j in jobs)
    guarded = [j for j in jobs if j["options"]["method"] == "guarded"]
    # Construct from constants and counts only. Never pass through any paths, hashes or user strings.
    d = validate(
        dict(
            schema="bglint-trial-1",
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
    returning = 0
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
        target_met=used >= 3 and returning >= 2,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="action", required=True)
    e = actions.add_parser("export")
    e.add_argument("out", type=Path)
    e.add_argument("--version", required=True)
    e.add_argument("--report", type=Path)
    e.add_argument("--previous", type=Path)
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
            ids = args.reviewed.read_text().splitlines() if args.reviewed else []
            if len(ids) != len(set(ids)) or any(
                not re.fullmatch("[0-9a-f]{32}", x) for x in ids
            ):
                raise ValueError("Expected unique team tokens")
            print(json.dumps(summarize(map(load, args.records), set(ids)), indent=2))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        p.error(str(error))


if __name__ == "__main__":
    main()
