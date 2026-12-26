"""Command line: serve the app, reseed the demo, or run the benchmark."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from erasureproof.config import REPO_ROOT, Settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="erasureproof", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Start the API and dashboard")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    commands.add_parser("seed", help="Reload the synthetic data")
    evaluate = commands.add_parser("evaluate", help="Run the benchmark and write the report")
    evaluate.add_argument("--out", type=Path, default=REPO_ROOT / "docs")
    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn

        from erasureproof.api.app import create_app

        uvicorn.run(create_app(), host=args.host, port=args.port, log_level="info")
    elif args.command == "seed":
        from erasureproof.service import ErasureService

        ErasureService(Settings()).reset()
        print("Synthetic data loaded.")
    else:
        from erasureproof.evaluation.harness import run_benchmark
        from erasureproof.evaluation.report import render_markdown

        def show(fraction: float, message: str) -> None:
            if sys.stdout.isatty():
                print(f"\r{fraction:4.0%}  {message:<60}", end="", flush=True)

        result = run_benchmark(show)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "EVALUATION_REPORT.md").write_text(render_markdown(result), encoding="utf-8")
        (args.out / "evaluation.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(f"\nWrote {args.out / 'EVALUATION_REPORT.md'}")
        for s in result["strategies"]:
            print(
                f"{s['title']:<28} copies {s['deletion_completeness']:6.1%}   "
                f"leakage {s['residual_leakage']:6.1%}   utility {s['utility_retention']:6.1%}"
            )


if __name__ == "__main__":
    main()
