"""
Evaluation runner: measures retrieval quality against the eval dataset.

All metrics are domain-based — no exact URL matching needed.
This makes the eval stable across days without manual maintenance.

Metrics:
  Domain Recall    — of expected_domains, what fraction appeared in top-k?
                     "Did youtube.com show up for a YouTube query?"
  Domain Precision — of the k results returned, what fraction are from expected_domains?
                     "Was the retriever focused, or did it return irrelevant domains?"
  Domain MRR       — reciprocal rank of the first result from an expected domain.
                     1.0 = first result was right domain, 0.5 = second, 0.2 = fifth.
  Latency (ms)     — wall-clock time for the retrieval call.
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

EVAL_DATASET = Path(__file__).parent / "eval_dataset.json"
DEFAULT_K = 10


def _load_cases() -> list[dict]:
    with open(EVAL_DATASET) as f:
        return json.load(f)["cases"]


def run_case(case: dict, k: int = DEFAULT_K) -> dict:
    """Run a single eval case and return its metrics."""
    from pipelines.retrieval import retrieve

    query            = case["query"]
    expected_domains = set(case.get("expected_domains", []))

    t0 = time.time()
    hits = retrieve(query, k=k)
    latency_ms = (time.time() - t0) * 1000

    retrieved_urls    = [h["metadata"]["url"]    for h in hits]
    retrieved_domains = [h["metadata"]["domain"] for h in hits]  # ordered list, not set
    retrieved_domain_set = set(retrieved_domains)

    # --- Domain Recall ---
    # Of the domains we expected, how many showed up anywhere in top-k?
    domain_recall = None
    if expected_domains:
        hit = expected_domains & retrieved_domain_set
        domain_recall = len(hit) / len(expected_domains)

    # --- Domain Precision ---
    # Of the k results returned, what fraction came from an expected domain?
    domain_precision = None
    if expected_domains and retrieved_domains:
        relevant = sum(1 for d in retrieved_domains if d in expected_domains)
        domain_precision = relevant / len(retrieved_domains)

    # --- Domain MRR ---
    # Reciprocal rank of the first result that belongs to an expected domain.
    domain_mrr = 0.0
    if expected_domains:
        for rank, d in enumerate(retrieved_domains, 1):
            if d in expected_domains:
                domain_mrr = 1.0 / rank
                break

    return {
        "id":               case["id"],
        "query":            query,
        "n_hits":           len(hits),
        "domain_recall":    domain_recall,
        "domain_precision": domain_precision,
        "domain_mrr":       domain_mrr,
        "latency_ms":       round(latency_ms, 1),
        "top_domains":      retrieved_domains[:5],
        "hits":             hits,
    }


def run_all_cases(k: int = DEFAULT_K) -> list[dict]:
    cases = _load_cases()
    results = []
    for case in cases:
        print(f"  [{case['id']}] {case['query'][:55]}...", end=" ", flush=True)
        result = run_case(case, k=k)
        _print_case_summary(result)
        results.append(result)
    return results


def aggregate(results: list[dict]) -> dict:
    def _avg(lst): return round(sum(lst) / len(lst), 3) if lst else None

    recalls    = [r["domain_recall"]    for r in results if r["domain_recall"]    is not None]
    precisions = [r["domain_precision"] for r in results if r["domain_precision"] is not None]
    mrrs       = [r["domain_mrr"]       for r in results if r["domain_mrr"]       > 0]
    latencies  = [r["latency_ms"]       for r in results]

    return {
        "n_cases":             len(results),
        "avg_domain_recall":   _avg(recalls),
        "avg_domain_precision":_avg(precisions),
        "avg_domain_mrr":      _avg(mrrs),
        "avg_latency_ms":      round(sum(latencies) / len(latencies), 1),
        "p95_latency_ms":      round(sorted(latencies)[int(len(latencies) * 0.95)], 1) if latencies else None,
    }


def _print_case_summary(r: dict):
    parts = []
    if r["domain_recall"]    is not None: parts.append(f"Recall={r['domain_recall']:.2f}")
    if r["domain_precision"] is not None: parts.append(f"Precision={r['domain_precision']:.2f}")
    if r["domain_mrr"]       > 0:         parts.append(f"MRR={r['domain_mrr']:.2f}")
    parts.append(f"{r['latency_ms']}ms")
    print(", ".join(parts))
