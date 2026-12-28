"""Replay three jobs and measure the Python process plus workers. Requires psutil."""
from pathlib import Path
import argparse
import csv
import json
import subprocess
import sys
import tempfile
import time
import psutil

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("cli", type=Path)
parser.add_argument("out", type=Path)
args = parser.parse_args()
with args.out.open("x", newline="") as out, tempfile.TemporaryDirectory() as folder:
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow("jobs threads cache materials wall_ms peak_sum_rss_kib estimated_mib".split())
    baseline = None
    for jobs, threads in [(1, 4), (2, 2)]:
        for mode in ("cold", "hot"):
            target = Path(folder) / (str(jobs) + mode)
            cmd = [sys.executable, root/"tools/bglint_batch.py", root/"examples/batch.json",
                   "--cli", args.cli.resolve(), "--out", target, "--cache", Path(folder)/str(jobs),
                   "--threads", str(threads), "--jobs", str(jobs)]
            with subprocess.Popen(cmd) as task:
                process = psutil.Process(task.pid)
                peak = 0
                while task.poll() is None:
                    try:
                        tree = [process] + process.children(recursive=True)
                        peak = max(peak, sum(p.memory_info().rss for p in tree))
                    except psutil.NoSuchProcess:
                        pass
                    time.sleep(.005)
                if task.returncode:
                    raise RuntimeError("Batch failed")
            report = json.loads((target/"report.json").read_text())
            outputs = [j["outputs"] for j in report["jobs"]]
            if baseline is None:
                baseline = outputs
            assert baseline == outputs
            assert all(j["source"] == ("bake" if mode == "cold" else "cache") for j in report["jobs"])
            writer.writerow([jobs, threads, mode, len(outputs), report["wall_ms"], peak//1024,
                             report["estimated_peak_mib"]])
