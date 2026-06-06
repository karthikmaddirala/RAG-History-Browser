import json
from datetime import datetime
from fastapi import APIRouter, BackgroundTasks
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from pipelines import ingestion, retrieval
from services import llm, reranker

router = APIRouter()

class HistoryEntry(BaseModel):
    url: str
    title: str | None = None
    visit_time: int = 0

class IngestRequest(BaseModel):
    entries: list[HistoryEntry]

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    query: str
    history: list[ChatMessage] = []


@router.get("/health")
def health_route():
    from services import vectorstore, bm25_index
    from services.sync import _read_last_sync
    count = vectorstore.collection.count()
    return {
        "status": "ok",
        "chromadb_count": count,
        "bm25_index_size": bm25_index._bm25.corpus_size if bm25_index._bm25 else 0,
        "last_sync_unix": _read_last_sync(),
    }


@router.post("/sync")
def sync_route(background_tasks: BackgroundTasks):
    from services.sync import run_sync
    background_tasks.add_task(run_sync)
    return {"status": "started"}


@router.post("/reset")
def reset_route():
    from services import vectorstore, bm25_index
    vectorstore.reset()
    bm25_index.rebuild()
    return {"status": "ok"}


@router.post("/ingest")
def ingest_route(req: IngestRequest):
    n = ingestion.ingest([e.model_dump() for e in req.entries])
    return {"ingested": n}


_AGENT_SYSTEM = """You decide whether to search the user's browsing history or answer from the conversation.

Reply with ONLY ONE of these two formats — nothing else:
  SEARCH: <query>
  ANSWER

Use SEARCH when the user asks about anything they visited, watched, read, or searched online.
Use ANSWER only when the conversation already contains the information needed.

Examples:
"what did I search on google last week" → SEARCH: google searches last week
"what youtube videos did I watch" → SEARCH: youtube videos
"AI articles I read" → SEARCH: AI articles
"can you show the exact dates" → SEARCH: AI articles
"tell me more about the first result" → ANSWER
"summarise what you just said" → ANSWER"""


_ANSWER_SYSTEM = """You are a helpful personal assistant answering questions about the user's browsing history.
Answer naturally and conversationally. Synthesise the context into a meaningful response.
Don't just list URLs. If asked about dates or times, include them precisely.
Don't make up anything not in the provided context."""




def _build_context(hits: list[dict]) -> str:
    lines = []
    for h in hits:
        ts = h["metadata"].get("visit_time", 0)
        try:
            date = datetime.fromtimestamp(ts).strftime("%b %d, %Y %H:%M") if ts else ""
        except (OSError, ValueError, OverflowError):
            date = ""
        doc = h.get("document") or h["metadata"].get("title", "")
        lines.append(f"[{date}] {doc}" if date else doc)
    return "\n".join(lines)


def _retrieve(search_query: str) -> tuple[list[dict], str]:
    """Retrieve, rerank to sort, return top 15. No score threshold — LLM decides relevance."""
    hits = retrieval.retrieve(search_query, k=20)
    if not hits:
        return [], ""
    ranked = reranker.rerank(search_query, hits)
    top = ranked[:15]
    return top, _build_context(top)


@router.post("/chat")
def chat_route(req: ChatRequest):
    history = [{"role": m.role, "content": m.content} for m in req.history]

    def _stream():
        # Immediately open the HTTP response so the browser doesn't timeout waiting
        yield json.dumps({"status": "thinking"}) + "\n"

        # Step 1: LLM decides whether to search or answer
        decision = llm.chat(
            [{"role": "system", "content": _AGENT_SYSTEM}, *history, {"role": "user", "content": req.query}],
            temperature=0.0,
        ).strip()

        first_line = decision.splitlines()[0].strip().upper()
        skip_retrieval = first_line == "ANSWER"

        if skip_retrieval:
            relevant = []
            injected = req.query
        else:
            search_query = decision.splitlines()[0][7:].strip() if first_line.startswith("SEARCH:") else req.query
            relevant, context = _retrieve(search_query)
            if relevant:
                injected = (
                    f"[Search results for: '{search_query}']\n{context}\n\n"
                    f"Now answer the user's question: {req.query}"
                )
            else:
                injected = (
                    f"[Search for '{search_query}' returned no results]\n"
                    f"Tell the user you couldn't find relevant data and suggest rephrasing."
                )

        # Step 2: Stream the answer
        messages = [
            {"role": "system", "content": _ANSWER_SYSTEM},
            *history,
            {"role": "user", "content": injected},
        ]
        for token in llm.stream_chat(messages, temperature=0.7):
            yield json.dumps({"token": token}) + "\n"
        yield json.dumps({"hits": relevant, "done": True}) + "\n"

    return StreamingResponse(_stream(), media_type="application/x-ndjson")
