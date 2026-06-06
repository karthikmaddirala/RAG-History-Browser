"""
Experiment tracker using MLflow.

Every eval run is logged as an MLflow run under the "history-rag" experiment.
MLflow stores runs locally in ./mlruns/ by default.

To view the UI:
  mlflow ui          # opens http://localhost:5000

In the UI you can:
  - Compare any two runs side by side
  - See which config produced the best Recall@k
  - Plot metrics over time as you iterate

MLflow concepts used here:
  Parameters  — config values you control (TOP_K, embedding_model, etc.)
  Metrics     — numbers you measure (recall, MRR, latency)
  Artifacts   — files attached to a run (per-case results JSON)
  Tags        — freeform labels (git hash, your run label)
"""

import json
import subprocess
import sys
from pathlib import Path

import mlflow

sys.path.insert(0, str(Path(__file__).parent.parent))

MLFLOW_EXPERIMENT = "history-rag"
# SQLite backend — more reliable than filesystem store on Windows
_DB_PATH   = Path(__file__).parent.parent / "mlflow.db"
_DB_URI    = f"sqlite:///{_DB_PATH}"


def _setup_mlflow():
    mlflow.set_tracking_uri(_DB_URI)
    mlflow.set_experiment(MLFLOW_EXPERIMENT)


def _git_hash() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
        ).decode().strip()
    except Exception:
        return "unknown"


def run_experiment(label: str = "", k: int = 10) -> dict:
    """
    Run a full eval and log results to MLflow.
    Only logs to MLflow when ENV=development — no-ops silently in production.
    Returns (metrics, case_results, run_id).
    """
    from config import EMBEDDING_MODEL, TOP_K, OLLAMA_MODEL, ENV
    from llmops.eval_runner import run_all_cases, aggregate

    if ENV != "development":
        print("Warning: eval pipeline is a development tool. Set ENV=development to enable MLflow tracking.")

    _setup_mlflow()

    print(f"\nRunning eval (k={k})...")
    case_results = run_all_cases(k=k)
    metrics      = aggregate(case_results)

    with mlflow.start_run(run_name=label or None):

        # --- Parameters (what you configured) ---
        mlflow.log_param("embedding_model", EMBEDDING_MODEL)
        mlflow.log_param("top_k",           TOP_K)
        mlflow.log_param("llm_model",       OLLAMA_MODEL)
        mlflow.log_param("eval_k",          k)

        # --- Tags (metadata) ---
        mlflow.set_tag("git_hash", _git_hash())
        if label:
            mlflow.set_tag("label", label)

        # --- Aggregate metrics ---
        for key in ("avg_domain_recall", "avg_domain_precision", "avg_domain_mrr",
                    "avg_latency_ms", "p95_latency_ms",
                    "avg_faithfulness", "avg_judge_score"):
            if metrics.get(key) is not None:
                mlflow.log_metric(key, metrics[key])

        # --- Per-case metrics ---
        for r in case_results:
            cid = r["id"].replace("-", "_")
            if r.get("domain_recall")    is not None: mlflow.log_metric(f"{cid}_recall",     r["domain_recall"])
            if r.get("domain_precision") is not None: mlflow.log_metric(f"{cid}_precision",  r["domain_precision"])
            if r.get("domain_mrr", 0)   > 0:          mlflow.log_metric(f"{cid}_mrr",        r["domain_mrr"])
            if r.get("faithfulness")    is not None:  mlflow.log_metric(f"{cid}_faithfulness",r["faithfulness"])
            if r.get("score")           is not None:  mlflow.log_metric(f"{cid}_judge_score", r["score"])
            mlflow.log_metric(f"{cid}_latency_ms", r["latency_ms"])

        # --- Artifact: full case results as JSON ---
        # Strip hits before saving — they are large and not useful in the artifact
        slim = [{field: val for field, val in r.items() if field != "hits"} for r in case_results]
        mlflow.log_dict({"cases": slim, "aggregate": metrics}, "eval_results.json")

        run_id = mlflow.active_run().info.run_id

    return metrics, case_results, run_id


def print_report(metrics: dict):
    print("\n" + "=" * 55)
    print("  Eval Results")
    print("-" * 55)

    def _fmt(val, hint=""):
        if val is None:
            return f"n/a  ({hint})" if hint else "n/a"
        return f"{val:.3f}" if isinstance(val, float) else str(val)

    print(f"  Avg Domain Recall:      {_fmt(metrics.get('avg_domain_recall'))}")
    print(f"  Avg Domain Precision:   {_fmt(metrics.get('avg_domain_precision'))}")
    print(f"  Avg Domain MRR:         {_fmt(metrics.get('avg_domain_mrr'))}")
    print(f"  Avg Faithfulness:       {_fmt(metrics.get('avg_faithfulness'),    'run with --judge flag')}")
    print(f"  Avg Judge Score:        {_fmt(metrics.get('avg_judge_score'),     'run with --judge flag')}")
    print(f"  Avg Latency:            {_fmt(metrics.get('avg_latency_ms'))} ms")
    print(f"  P95 Latency:            {_fmt(metrics.get('p95_latency_ms'))} ms")
    print("=" * 55)
    print(f"  View full history: mlflow ui --backend-store-uri ./mlruns --port 5001")
    print("=" * 55)
