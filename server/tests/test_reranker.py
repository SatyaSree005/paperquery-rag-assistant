"""A fake model is used, so nothing is downloaded. Run from the server folder:  python -m pytest tests"""
import sys
from pathlib import Path

from langchain_core.documents import Document

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules import reranker


class FakeModel:
    """Scores a chunk by the number written in it."""
    def predict(self, pairs):
        return [float(text) for _, text in pairs]


def test_best_chunks_are_kept_in_order(monkeypatch):
    monkeypatch.setattr(reranker, "get_reranker", FakeModel)
    docs = [Document(page_content=str(n)) for n in (3, 9, 1, 7, 5, 8, 2, 6, 4)]
    assert [d.page_content for d in reranker.rerank("question", docs)] == ["9", "8", "7", "6", "5", "4"]


def test_no_chunks_does_not_load_the_model(monkeypatch):
    def fail():
        raise AssertionError("the model should not be loaded")
    monkeypatch.setattr(reranker, "get_reranker", fail)
    assert reranker.rerank("question", []) == []
