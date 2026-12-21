"""Does the API start and answer? Run from the server folder:  python -m pytest tests

Pinecone, the embedding model and the LLM are faked, and real network calls are
blocked, so these tests need no API key and download nothing.
"""
import importlib
import socket
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    real_connect = socket.socket.connect

    def local_only(self, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            raise RuntimeError(f"A test tried to reach the network: {address}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("PINECONE_API_KEY", "fake")
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    monkeypatch.chdir(tmp_path)  # importing the app creates ./uploaded_docs

    # The app connects to Pinecone while it is being imported, so the fake must be in place first
    pinecone = MagicMock()
    pinecone.return_value.list_indexes.return_value = [{"name": "medicalindex-local"}]
    monkeypatch.setattr("pinecone.Pinecone", pinecone)

    return TestClient(importlib.import_module("main").app)


def test_metrics_answers(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    assert {"total_requests", "latency_p50_ms", "latency_p95_ms"} <= response.json().keys()


def test_ask_returns_answer_and_sources_and_is_counted(client, monkeypatch):
    route = sys.modules["routes.ask_question"]
    monkeypatch.setattr(route, "Pinecone", MagicMock())
    monkeypatch.setattr(route, "HuggingFaceEmbeddings", MagicMock())
    monkeypatch.setattr(route, "get_llm_chain", lambda retriever: lambda inputs: {
        "result": "It uses a graph neural network.",
        "source_documents": [Document(page_content="...", metadata={"source": "paper.pdf"})],
    })
    before = client.get("/metrics").json()["total_requests"]

    response = client.post("/ask/", data={"question": "Which model is used?"})

    assert response.status_code == 200
    assert response.json()["response"] == "It uses a graph neural network."
    assert response.json()["sources"] == ["paper.pdf"]
    assert client.get("/metrics").json()["total_requests"] == before + 1


def test_ask_without_a_question_is_rejected(client):
    assert client.post("/ask/").status_code == 422


def test_upload_reports_indexed_and_rejected_files(client, monkeypatch):
    route = sys.modules["routes.upload_pdfs"]
    result = {"indexed": ["paper.pdf"], "rejected": [{"file": "bill.pdf", "reason": "An invoice."}]}
    monkeypatch.setattr(route, "load_vectorstore", lambda files: result)

    response = client.post("/upload_pdfs/", files=[("files", ("paper.pdf", b"%PDF-", "application/pdf"))])

    assert response.status_code == 200
    assert response.json() == {"messages": "Files processed", **result}
