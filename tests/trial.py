"""Exercise offline data minimization and return criteria with disposable fixtures only."""

from datetime import timedelta
import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory

tools = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(tools))
from bglint_trial import summarize, today, validate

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
                        inputs={"path": "private"},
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
    run([*cmd, "--consent"], check=True)
    text = record.read_text()
    assert "secret" not in text and "private" not in text
    d = validate(json.loads(text))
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
            voluntary=voluntary,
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
    try:
        summarize(items + items, ids)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate counted")
    print(
        "Consent, redaction, distinct teams, 14-day boundary and duplicate rejection verified"
    )
