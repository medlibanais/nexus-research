"""Run the deterministic benchmark (multi-agent vs. single-agent baseline).

    cd apps/api && .venv/Scripts/python ../../evaluations/runners/run_benchmark.py            # writes results/latest.json
    cd apps/api && .venv/Scripts/python ../../evaluations/runners/run_benchmark.py --cases vdb-rag --out -

Uses only the mock provider and the fixture corpus: no network access, no API keys, no cost.
Results are written by this script only; nothing in the application computes benchmark numbers.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.evaluation.benchmark import main_sync  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", type=Path, default=ROOT / "evaluations" / "datasets" / "benchmark_v1.json")
    parser.add_argument("--out", default=str(ROOT / "evaluations" / "results" / "latest.json"),
                        help="output file, or '-' to print to stdout only")
    parser.add_argument("--cases", nargs="*", help="run only these case ids")
    parser.add_argument("--mock-latency", type=float, default=0.05, help="per-call mock latency (same for both systems)")
    parser.add_argument("--no-robustness", action="store_true")
    args = parser.parse_args()
    out = None if args.out == "-" else Path(args.out)
    results = main_sync(args.dataset, out, mock_latency=args.mock_latency, case_ids=args.cases,
                        include_robustness=not args.no_robustness)
    if out is None:
        print(json.dumps(results, indent=2))
    else:
        print(f"wrote {out}")
    for key, system in results["systems"].items():
        print(f"\n{system['label']} ({key})")
        for metric, value in system["metrics"].items():
            print(f"  {results['metric_labels'][metric]:<62} {value}")


if __name__ == "__main__":
    main()
