import os
import pytest
from fastapi.testclient import TestClient

# Must be set before any app modules are imported so config.py picks up the test DB path
os.environ["CHROMA_PATH"] = "./chroma_test"


@pytest.fixture(scope="session", autouse=True)
def clean_test_db():
    """Wipe the test ChromaDB collection before the session so tests start clean."""
    from services import vectorstore
    from config import COLLECTION_NAME

    try:
        vectorstore._client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass

    vectorstore.collection = vectorstore._client.get_or_create_collection(COLLECTION_NAME)


@pytest.fixture(scope="session")
def client():
    from main import app
    with TestClient(app) as c:
        yield c
