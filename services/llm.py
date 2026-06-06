import json
import httpx
from config import OLLAMA_BASE_URL, OLLAMA_MODEL


def stream_chat(messages: list[dict], temperature: float = 0.0):
    """Yield token strings from Ollama as they arrive."""
    with httpx.stream(
        "POST",
        f"{OLLAMA_BASE_URL}/api/chat",
        json={
            "model": OLLAMA_MODEL,
            "messages": messages,
            "stream": True,
            "options": {"temperature": temperature},
        },
        timeout=120.0,
    ) as resp:
        resp.raise_for_status()
        try:
            for line in resp.iter_lines():
                if not line:
                    continue
                chunk = json.loads(line)
                token = chunk.get("message", {}).get("content", "")
                if token:
                    yield token
                if chunk.get("done"):
                    break
        except GeneratorExit:
            pass


def chat(messages: list[dict], temperature: float = 0.0) -> str:
    return "".join(stream_chat(messages, temperature))
