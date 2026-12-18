import argparse
import asyncio
from app.evals.runner import SUITES, run_all_evals


def main() -> None:
    parser = argparse.ArgumentParser(description="Growth OS Evals CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd = sub.add_parser("run", help="Run golden evaluation suites")
    run_cmd.add_argument("--agent", choices=SUITES, help="Run one eval suite")
    run_cmd.add_argument("--live", action="store_true", help="Use live Gemini (requires GEMINI_API_KEY)")

    args = parser.parse_args()
    if args.command == "run":
        try:
            report = asyncio.run(run_all_evals(agent_filter=args.agent, use_live=args.live))
        except ValueError as exc:
            parser.error(str(exc))
        print(f"\nGrowth OS Eval Report ({report['provider']}) — {report['passed']}/{report['total']} ({report['pass_rate']}%)")
        print("-" * 64)
        for s in report["suites"]:
            pct = round((s["passed"] / max(1, s["total"])) * 100.0, 1)
            print(f"  {s['suite']:20s}  {s['passed']}/{s['total']}  ({pct}%)  [{s['mode']}]")
            for case in s["details"]:
                if case.get("error"):
                    reason = case["http_status"] or case["error"]
                    print(f"    ERROR {case['case']} ({reason})")
                elif not case["passed"]:
                    print(f"    FAIL {case['case']}")
        print("-" * 64)
        print("Saved: app/evals/results/latest.json\n")
        if report["passed"] != report["total"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
