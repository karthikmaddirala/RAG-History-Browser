"""
CLI entry point for the LLMOps evaluation pipeline.

Usage:
  python llmops/run_eval.py                        # domain-based retrieval eval only
  python llmops/run_eval.py --judge                # + answer quality + faithfulness (custom judge)
  python llmops/run_eval.py --ragas                # full RAGAS eval (context precision/recall + faithfulness + answer relevancy)
  python llmops/run_eval.py --label "top_k=20"    # label this run in MLflow
  mlflow ui                                        # open the MLflow UI at localhost:5001

Eval frameworks:
  --ragas   Standard two-phase RAG evaluation using the RAGAS framework.
            Phase 1 (Retrieval): Context Precision, Context Recall
            Phase 2 (Generation): Faithfulness, Answer Relevancy

  --judge   Custom LLM-as-judge pipeline (quality score 1-5 + faithfulness).
            Faster than RAGAS but non-standard.

Runs against your real ChromaDB.
Make sure the dev DB has data first:
  python scripts/load_chrome_history.py --full
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def cmd_run(args):
    if args.ragas:
        _run_ragas(args)
        return

    from llmops.experiment_tracker import run_experiment, print_report

    metrics, case_results, run_id = run_experiment(label=args.label, k=args.k)
    print_report(metrics)

    if args.judge:
        judge_metrics = _run_judge(case_results)
        # Use the exact run_id from this experiment — not a search
        _log_judge_metrics(run_id, judge_metrics, case_results)
        metrics.update(judge_metrics)
        print_report(metrics)


def _run_ragas(args):
    """Run the full RAGAS two-phase evaluation pipeline."""
    from llmops.ragas_eval import run_ragas_eval, log_to_mlflow, print_report

    print("\nRunning two-phase RAGAS evaluation...")
    print("  Phase 1: Context Precision + Context Recall")
    print("  Phase 2: Faithfulness + Answer Relevancy\n")

    aggregate, result, raw_samples = run_ragas_eval(k=args.k)
    log_to_mlflow(args.label, aggregate, result, raw_samples)
    print_report(aggregate)


def _run_judge(case_results: list[dict]) -> dict:
    """Generate answers and score quality + faithfulness for each case."""
    from routes.api import _build_context
    from services.llm import chat
    from llmops.llm_judge import judge_batch, faithfulness_batch

    _SYSTEM = (
        "You are a personal assistant with access to the user's browsing history. "
        "Given a list of pages the user visited, write a short natural response. "
        "Mention every page title and its date. Be conversational and concise."
    )

    judge_cases = []
    for r in case_results:
        hits        = r.get("hits", [])
        sorted_hits = sorted(hits[:10], key=lambda h: h["metadata"].get("visit_time", 0), reverse=True)
        context     = _build_context(sorted_hits)
        answer      = chat([
            {"role": "system", "content": _SYSTEM},
            {"role": "user",   "content": f"Context:\n{context}\n\nQuestion: {r['query']}"},
        ], temperature=0.3)
        judge_cases.append({
            "id":      r["id"],
            "query":   r["query"],
            "context": context,
            "answer":  answer,
        })

    # Overall quality (1-5)
    print("\nOverall quality scores:")
    quality_results = judge_batch(judge_cases)

    # Faithfulness (claim verification)
    print("\nFaithfulness (hallucination check):")
    faith_results = faithfulness_batch(judge_cases)

    # Aggregate
    scores      = [r["score"]       for r in quality_results if r.get("score")       is not None]
    faithscores = [r["faithfulness"] for r in faith_results   if r.get("faithfulness") is not None]

    avg_judge     = round(sum(scores)      / len(scores),      3) if scores      else None
    avg_faith     = round(sum(faithscores) / len(faithscores), 3) if faithscores else None

    if avg_judge is not None:
        print(f"\n  Avg answer quality:  {avg_judge:.2f}/5")
    if avg_faith is not None:
        print(f"  Avg faithfulness:    {avg_faith:.2f}  (1.0 = no hallucination)")

    # Merge everything back into case_results so _log_judge_metrics can log it all
    quality_by_id = {r["id"]: r for r in quality_results}
    faith_by_id   = {r["id"]: r for r in faith_results}
    answer_by_id  = {c["id"]: c for c in judge_cases}
    for r in case_results:
        r["answer"]             = answer_by_id.get(r["id"], {}).get("answer", "")
        r["context"]            = answer_by_id.get(r["id"], {}).get("context", "")
        r["score"]              = quality_by_id.get(r["id"], {}).get("score")
        r["reason"]             = quality_by_id.get(r["id"], {}).get("reason", "")
        r["faithfulness"]       = faith_by_id.get(r["id"], {}).get("faithfulness")
        r["unsupported_claims"] = faith_by_id.get(r["id"], {}).get("unsupported_claims", [])

    return {"avg_judge_score": avg_judge, "avg_faithfulness": avg_faith}


def _log_judge_metrics(run_id: str, judge_metrics: dict, case_results: list[dict]):
    """Log aggregate metrics, per-case metrics, and full answer artifacts to MLflow."""
    import mlflow
    from pathlib import Path
    mlflow.set_tracking_uri(f"sqlite:///{Path(__file__).parent.parent / 'mlflow.db'}")
    client = mlflow.tracking.MlflowClient()

    # Aggregate metrics
    for key, val in judge_metrics.items():
        if val is not None:
            client.log_metric(run_id, key, val)

    # Per-case metrics
    for r in case_results:
        cid = r["id"].replace("-", "_")
        if r.get("score")        is not None: client.log_metric(run_id, f"{cid}_judge_score",  r["score"])
        if r.get("faithfulness") is not None: client.log_metric(run_id, f"{cid}_faithfulness", r["faithfulness"])

    # Full outputs artifact — readable in MLflow UI under Artifacts → answers.md
    lines = ["# Eval Run — Full Outputs\n"]
    for r in case_results:
        lines.append(f"## [{r['id']}]  {r['query']}\n")

        lines.append("### Retrieved Context")
        lines.append(r.get("context") or "_no context_")
        lines.append("")

        lines.append("### Answer")
        lines.append(r.get("answer") or "_no answer_")
        lines.append("")

        score = r.get("score")
        faith = r.get("faithfulness")
        lines.append(f"**Judge Score:** {score}/5   |   **Faithfulness:** {faith}")
        if r.get("reason"):
            lines.append(f"**Reason:** {r['reason']}")
        if r.get("unsupported_claims"):
            lines.append("\n**Hallucinated claims:**")
            for c in r["unsupported_claims"]:
                lines.append(f"- {c}")
        lines.append("\n---\n")

    client.log_text(run_id, "\n".join(lines), "answers.md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="History RAG — LLMOps eval pipeline")
    parser.add_argument("--label", default="",  help="Label for this run in MLflow")
    parser.add_argument("--k",     default=10,  type=int, help="Top-k for retrieval eval")
    parser.add_argument("--judge", action="store_true",   help="Custom LLM judge: answer quality (1-5) + faithfulness")
    parser.add_argument("--ragas", action="store_true",   help="RAGAS eval: context precision/recall + faithfulness + answer relevancy")
    args = parser.parse_args()
    cmd_run(args)
