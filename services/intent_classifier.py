from services import llm

_SYSTEM = """You classify browsing history queries into one of two intents.

listing  — the user wants a general list of ALL websites with no specific topic or site.
           Examples: "what did I visit today", "show all sites from last week",
                     "what have I been browsing", "list my history yesterday"

semantic — the user is looking for specific content, topics, pages, or a specific website/platform.
           Any mention of a specific site, platform, or topic means semantic.
           Examples: "python tutorials", "that recipe I looked at",
                     "machine learning articles last week", "news about AI",
                     "youtube videos I watched", "github repos I visited",
                     "things I read on medium", "amazon products I looked at"

Reply with exactly one word: listing or semantic."""


def classify(query: str) -> str:
    result = llm.chat([
        {"role": "system", "content": _SYSTEM},
        {"role": "user",   "content": query},
    ])
    return "listing" if "listing" in result.lower() else "semantic"
