"""Stress test: (1) failure-inject + resume on every one of the 12 agents, (2) repeated sequential runs,
(3) concurrent runs. Prints a markdown table and writes benchmark/stress_results.json.

Run:  python -m benchmark.stress_test [--runs 10] [--workers 4]
Results are measured, never hardcoded.
"""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from esg_platform.agents.workflow import resume_esg_workflow, run_esg_workflow
from esg_platform.db.database import init_db
from esg_platform.services.demo_loader import load_demo_dataset

AGENTS = [
    "orchestrator", "planner", "research", "web_search", "web_scraping", "document_extraction",
    "rag", "esg_mapping", "verification", "calculation", "compliance", "report_generation",
]


def _fresh(tmp: Path, name: str):
    db, ck = tmp / f"{name}.db", tmp / f"{name}_ck.db"
    init_db(db)
    demo = load_demo_dataset(db)
    return db, ck, [d["id"] for d in demo["documents"]]


def _run(tmp: Path, name: str, inject: str = ""):
    db, ck, ids = _fresh(tmp, name)
    t0 = time.perf_counter()
    res = run_esg_workflow("stress", "BRSR", "Vardhman Precision Tech Ltd", "FY2024-25", ids,
                           inject_failure_node=inject, db_path=db, checkpoint_db_path=ck)
    return db, ck, res, time.perf_counter() - t0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    out: dict = {}
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)

        rec = []
        for a in AGENTS:
            db, ck, res, _ = _run(tmp, f"inj_{a}", a)
            failed_ok = res.get("status") == "FAILED" and res.get("failed_node") == a
            r2 = resume_esg_workflow(res["run_id"], db_path=db, checkpoint_db_path=ck) if failed_ok else {}
            resumed_ok = len(r2.get("completed_agents", [])) == 12
            rec.append({"agent": a, "failure_caught": failed_ok, "resume_completed_12": resumed_ok})
        out["failure_recovery"] = rec

        lat, ok = [], 0
        for i in range(args.runs):
            _, _, res, dt = _run(tmp, f"seq_{i}")
            lat.append(dt)
            ok += res.get("status") == "COMPLETED" and len(res.get("completed_agents", [])) == 12
        out["sequential"] = {"runs": args.runs, "success": ok, "mean_s": round(statistics.mean(lat), 2),
                             "p95_s": round(sorted(lat)[max(0, int(len(lat) * 0.95) - 1)], 2)}

        t0 = time.perf_counter()
        with ThreadPoolExecutor(args.workers) as ex:
            rs = list(ex.map(lambda i: _run(tmp, f"par_{i}"), range(args.runs)))
        pok = sum(r[2].get("status") == "COMPLETED" for r in rs)
        out["concurrent"] = {"runs": args.runs, "workers": args.workers, "success": pok,
                             "wall_s": round(time.perf_counter() - t0, 2)}

    Path(__file__).with_name("stress_results.json").write_text(json.dumps(out, indent=2))
    fr = out["failure_recovery"]
    print("| Agent | Failure caught | Resume completed 12/12 |\n|---|---|---|")
    for r in fr:
        print(f"| {r['agent']} | {r['failure_caught']} | {r['resume_completed_12']} |")
    s, c = out["sequential"], out["concurrent"]
    print(f"\nSequential: {s['success']}/{s['runs']} ok, mean {s['mean_s']}s, p95 {s['p95_s']}s")
    print(f"Concurrent ({c['workers']} workers): {c['success']}/{c['runs']} ok, wall {c['wall_s']}s")


if __name__ == "__main__":
    main()
