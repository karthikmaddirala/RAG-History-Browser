"""
LLM-as-judge: scores answer quality and faithfulness using the local LLM.

Two separate functions because they measure different failure modes:

  judge_answer()      — overall quality score 1-5 (accuracy, completeness, clarity)
  check_faithfulness()— fraction of answer claims supported by retrieved context
                        This directly measures hallucination.

Faithfulness approach (RAGAS-style):
  Step 1: Extract every factual claim from the answer.
  Step 2: For each claim, ask the LLM: "Does the context support this?"
  Step 3: faithfulness = supported_claims / total_claims

  1.0 = every claim is grounded in context (no hallucination)
  0.6 = 40% of claims were invented by the LLM

Note: llama3.2:3b is a small model. Its self-evaluation isn't perfectly reliable,
but it gives a repeatable signal for comparing prompt versions and context formats.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

# ── Overall quality judge ────────────────────────────────────────────────────

_JUDGE_PROMPT = """\
You are evaluating the quality of an AI assistant's answer about a user's browsing history.

QUERY: {query}

RETRIEVED CONTEXT (pages the user actually visited):
{context}

ANSWER GIVEN:
{answer}

Rate the answer from 1 to 5 on these criteria:
- Accuracy: does the answer match what's in the context? No hallucinations?
- Completeness: does it mention all the pages in the context?
- Clarity: is it well-structured and easy to read?

Respond in exactly this format:
SCORE: <number 1-5>
REASON: <one sentence>"""


def judge_answer(query: str, context: str, answer: str) -> dict:
    """Rate an answer 1-5. Returns {"score", "reason", "raw"}."""
    from services.llm import chat
    raw    = chat([{"role": "user", "content": _JUDGE_PROMPT.format(
                    query=query, context=context, answer=answer)}], temperature=0.0)
    return {"score": _parse_score(raw), "reason": _parse_reason(raw), "raw": raw}


def judge_batch(cases: list[dict]) -> list[dict]:
    """Run judge on a list of {id, query, context, answer} dicts."""
    results = []
    for case in cases:
        print(f"  Judging [{case.get('id', '?')}]...", end=" ", flush=True)
        verdict = judge_answer(case["query"], case["context"], case["answer"])
        print(f"score={verdict['score']}/5")
        results.append({**case, **verdict})
    return results


# ── Faithfulness checker ─────────────────────────────────────────────────────

_CLAIMS_PROMPT = """\
Extract every factual claim from this answer as a numbered list.
A claim is a specific fact: a page title, a date, a URL, a topic, or any \
concrete statement about what the user did or visited.
Do not include vague phrases like "the user browsed" — only specific facts.

Answer:
{answer}

Numbered list of claims (one per line):"""

_VERIFY_PROMPT = """\
Context (pages the user actually visited):
{context}

Claim: {claim}

Is this claim directly supported by the context above?
Answer only YES or NO."""


def check_faithfulness(answer: str, context: str) -> dict:
    """
    Check what fraction of answer claims are supported by the retrieved context.

    Returns:
      faithfulness      — float 0-1 (1.0 = fully grounded, 0.0 = all hallucinated)
      supported         — count of supported claims
      total             — total claims extracted
      unsupported_claims— list of claims the LLM invented
    """
    from services.llm import chat

    # Step 1: extract claims
    claims_raw = chat([{"role": "user", "content": _CLAIMS_PROMPT.format(answer=answer)}],
                      temperature=0.0)
    claims = _parse_claims(claims_raw)

    if not claims:
        return {"faithfulness": None, "supported": 0, "total": 0, "unsupported_claims": []}

    # Step 2: verify each claim against context
    supported_list   = []
    unsupported_list = []
    for claim in claims:
        verdict = chat([{"role": "user", "content": _VERIFY_PROMPT.format(
                          context=context, claim=claim)}], temperature=0.0)
        if "YES" in verdict.upper():
            supported_list.append(claim)
        else:
            unsupported_list.append(claim)

    score = len(supported_list) / len(claims)
    return {
        "faithfulness":       round(score, 3),
        "supported":          len(supported_list),
        "total":              len(claims),
        "unsupported_claims": unsupported_list,
    }


def faithfulness_batch(cases: list[dict]) -> list[dict]:
    """Run faithfulness check on a list of {id, answer, context} dicts."""
    results = []
    for case in cases:
        print(f"  Faithfulness [{case.get('id', '?')}]...", end=" ", flush=True)
        result = check_faithfulness(case["answer"], case["context"])
        score  = result["faithfulness"]
        print(f"{score:.2f}  ({result['supported']}/{result['total']} claims supported)")
        if result["unsupported_claims"]:
            for c in result["unsupported_claims"]:
                print(f"    ✗ {c}")
        results.append({**case, **result})
    return results


# ── Parsers ──────────────────────────────────────────────────────────────────

def _parse_score(text: str) -> int | None:
    m = re.search(r"SCORE:\s*([1-5])", text)
    return int(m.group(1)) if m else None

def _parse_reason(text: str) -> str:
    m = re.search(r"REASON:\s*(.+)", text)
    return m.group(1).strip() if m else text.strip()

def _parse_claims(text: str) -> list[str]:
    """Extract numbered list items from LLM output."""
    lines  = text.strip().splitlines()
    claims = []
    for line in lines:
        line = line.strip()
        m = re.match(r"^\d+[\.\)]\s*(.+)", line)
        if m:
            claims.append(m.group(1).strip())
    return claims
