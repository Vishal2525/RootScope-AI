import argparse
import asyncio
import json
from pathlib import Path
from day5_evaluation import EvalRequest, evaluate_case
from day5_observability import span, metrics, export_langsmith_summary

def load_case(path=None):
    return EvalRequest.model_validate_json(
        (Path(path) if path else Path(__file__).parent/"day5_evaluation_dataset.json").read_text(encoding="utf-8"))

async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", help="Path to an evaluation request JSON file")
    parser.add_argument("--ragas", action="store_true")
    parser.add_argument("--deepeval", action="store_true")
    parser.add_argument("--langsmith", action="store_true")
    args = parser.parse_args()
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    req = load_case(args.case)
    with span("demo"):
        with span("deterministic_evaluation"):
            report = evaluate_case(req)
        if args.ragas:
            from day5_judges import ragas_scores
            with span("ragas"):
                report["ragas"] = await ragas_scores(req)
        if args.deepeval:
            from day5_judges import deepeval_tools
            with span("deepeval"):
                report["deepeval"] = deepeval_tools(req)
    print(json.dumps(report, indent=2))
    print(json.dumps(metrics(), indent=2))
    if args.langsmith:
        export_langsmith_summary()

if __name__ == "__main__":
    asyncio.run(main())
