"""Exercise offline data minimization and return criteria with disposable fixtures only."""

from datetime import timedelta
import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory

tools = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(tools))
from bglint_trial import summarize, today, validate, DETAILS

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = root / "private.json"
    record = root / "out.json"
    source.write_text(
        json.dumps(
            dict(
                schema=1,
                jobs=[
                    dict(
                        name="secret",
                        source="bake",
                        options={"method": "guarded"},
                        bake={"layout": "radial-xyz-peak-v1"},
                        inputs={
                            "path": "private",
                            "normal": {"sha256": "a" * 64},
                            "roughness": {"sha256": "b" * 64},
                        },
                    )
                ],
            )
        )
    )
    cmd = [
        sys.executable,
        tools / "bglint_trial.py",
        "export",
        record,
        "--report",
        source,
        "--version",
        "2.4.0",
        "--outcome",
        "used",
    ]
    assert run(cmd, capture_output=True).returncode and not record.exists()
    run(
        [
            *cmd,
            "--consent",
            "--first-result-minutes",
            "7",
            "--import-failures",
            "1",
            "--manual-fallbacks",
            "1",
        ],
        check=True,
    )
    text = record.read_text()
    assert "secret" not in text and "private" not in text
    d = validate(json.loads(text))
    assert "a" * 64 not in text and "b" * 64 not in text
    old = validate(
        dict({k: v for k, v in d.items() if k not in DETAILS}, schema="bglint-trial-1")
    )
    assert summarize([old], {old["team"]})["first_result_minutes_median"] is None
    again = root / "again.json"
    next_batch = root / "work.json"
    follow = [
        *cmd[:3],
        again,
        "--version",
        "2.8.0",
        "--outcome",
        "used",
        "--new-batch",
        "--previous",
        record,
        "--voluntary",
        "--consent",
        "--report",
        next_batch,
        "--baseline-report",
        source,
    ]
    next_batch.write_text(source.read_text().replace("secret", "rename"))
    assert run(follow, capture_output=True).returncode and not again.exists()
    next_batch.write_text(next_batch.read_text().replace("a" * 64, "c" * 64))
    run(follow, check=True)
    follow_up = validate(json.loads(again.read_bytes()))
    assert (
        follow_up["baseline_event"] == d["event"] and "c" * 64 not in again.read_text()
    )
    assert d["guarded"] == d["radial"] == d["baked"] == 1
    assert run([*cmd, "--consent"], capture_output=True).returncode
    for patch in (
        {"notes": "unsafe"},
        {"consent": False},
        {"materials": True},
        {"day": (today() + timedelta(days=1)).isoformat()},
    ):
        try:
            validate({**d, **patch})
        except ValueError:
            continue
        raise AssertionError(patch)

    def event(team, i, days, new=True, voluntary=True):
        return dict(
            d,
            team=str(team) * 32,
            event=f"{i:032x}",
            day=(today() - timedelta(days=days)).isoformat(),
            new_batch=new,
            voluntary=voluntary and new,
            baseline_event=f"{team:032x}" if new else None,
            different_inputs=new,
            first_result_minutes=None if new else 7,
        )

    items = [event(n, n, 14, False) for n in (1, 2, 3)]
    ids = {x["team"] for x in items}
    items += [
        event(1, 4, 0),
        event(2, 5, 1),
        event(3, 6, 0, True, False),
        event(1, 7, 0),
    ]
    assert summarize(items, ids)["voluntary_returning"] == 1
    items.append(event(2, 8, 0))
    assert (
        summarize(items, ids)["target_met"]
        and not summarize(items, set())["target_met"]
    )
    measured = summarize(items, ids)
    assert (
        measured["first_result_minutes_median"] == 7
        and measured["first_result_teams"] == 3
    )
    assert measured["confirmed_different_returns"] == 2 and measured[
        "manual_fallbacks"
    ] == len(items)
    unlinked = [
        dict(x, baseline_event="a" * 32) if x["new_batch"] else x for x in items
    ]
    assert not summarize(unlinked, ids)["target_met"]
    incidents = [dict(x, obstacle="quality") for x in items]
    assert summarize(incidents, ids)["affected_teams"]["quality"] == 3
    try:
        summarize(items + items, ids)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate counted")
    print(
        "Consent, redaction, distinct teams, 14-day boundary and duplicate rejection verified"
    )
