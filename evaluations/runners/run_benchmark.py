"""Run the deterministic benchmark (multi-agent vs. single-agent baseline).

    cd apps/api && .venv/Scripts/python ../../evaluations/runners/run_benchmark.py            # writes results/latest.json
    cd apps/api && .venv/Scripts/python ../../evaluations/runners/run_benchmark.py --cases vdb-rag --out -

Default (demo) mode uses only the mock provider and the fixture corpus: no network access, no API
keys, no cost. Results are written by this script only; nothing in the application computes
benchmark numbers.

Optional LIVE MODEL mode (costs money with paid providers; never run in CI): both systems use your
real model over the same frozen fixture corpus. The API key is read from the environment variable
NEXUS_BENCH_API_KEY, never from the command line. Results go to evaluations/results/live/ and never
replace latest.json (the demo results).

    NEXUS_BENCH_API_KEY=... .venv/Scripts/python ../../evaluations/runners/run_benchmark.py         --live-provider openai --live-model <model-id> [--cases vdb-rag]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.evaluation.benchmark import LiveModel, main_sync  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", type=Path, default=ROOT / "evaluations" / "datasets" / "benchmark_v1.json")
    parser.add_argument("--out", help="output file, or '-' to print to stdout only "
                        "(default: results/latest.json in demo mode, results/live/<...>.json in live mode)")
    parser.add_argument("--cases", nargs="*", help="run only these case ids")
    parser.add_argument("--mock-latency", type=float, default=0.05, help="per-call mock latency (same for both systems)")
    parser.add_argument("--no-robustness", action="store_true")
    parser.add_argument("--live-provider", help="provider kind for live mode, e.g. openai, anthropic, gemini, openai_compatible")
    parser.add_argument("--live-model", help="model id for live mode")
    parser.add_argument("--live-base-url", help="base URL (openai_compatible only)")
    args = parser.parse_args()
    results_dir = ROOT / "evaluations" / "results"
    live = None
    if args.live_provider or args.live_model:
        if not (args.live_provider and args.live_model):
            parser.error("--live-provider and --live-model must be given together")
        live = LiveModel(args.live_provider, args.live_model, os.environ.get("NEXUS_BENCH_API_KEY") or None,
                         args.live_base_url)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        safe = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in f"{live.kind}-{live.model}")
        default_out = results_dir / "live" / f"{safe}-{stamp}.json"
    else:
        default_out = results_dir / "latest.json"
    out = None if args.out == "-" else Path(args.out) if args.out else default_out
    if live and out is not None and out.resolve() == (results_dir / "latest.json").resolve():
        parser.error("live results must not overwrite the deterministic demo results (latest.json)")
    results = main_sync(args.dataset, out, mock_latency=args.mock_latency, case_ids=args.cases,
                        include_robustness=not args.no_robustness, live=live)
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
