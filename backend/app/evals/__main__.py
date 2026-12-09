import argparse
import asyncio
from app.evals.runner import run_all_evals


def main() -> None:
    parser = argparse.ArgumentParser(description="Growth OS Evals CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd = sub.add_parser("run", help="Run golden evaluation suites")
    run_cmd.add_argument("--agent", default=None, help="Filter suite: quality_gate | feedback_parser | reply_classifier")
    run_cmd.add_argument("--live", action="store_true", help="Use live Gemini provider if GEMINI_API_KEY is set")

    args = parser.parse_args()
    if args.command == "run":
        report = asyncio.run(run_all_evals(agent_filter=args.agent, use_live=args.live))
        print(f"\nGrowth OS Eval Report ({report['provider']}) — {report['passed']}/{report['total']} ({report['pass_rate']}%)")
        print("-" * 64)
        for s in report["suites"]:
            pct = round((s["passed"] / max(1, s["total"])) * 100.0, 1)
            print(f"  {s['suite']:20s}  {s['passed']}/{s['total']}  ({pct}%)")
        print("-" * 64)
        print("Saved: app/evals/results/latest.json\n")


if __name__ == "__main__":
    main()
