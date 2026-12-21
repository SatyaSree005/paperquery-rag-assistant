"""Run from the server folder:  python -m pytest tests

A fake LLM is used, so these tests need no API key and cost nothing.
"""
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.guardrails import MAX_CHARS, PaperCheck, check_research_paper


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return self.reply


def test_paper_is_accepted():
    llm = FakeLLM(PaperCheck(is_research_paper=True, reason="It has an abstract and references."))
    assert check_research_paper("Abstract. We propose a method. " * 20, llm).is_research_paper


def test_non_paper_is_rejected_with_a_reason():
    llm = FakeLLM(PaperCheck(is_research_paper=False, reason="This is an invoice."))
    result = check_research_paper("Invoice number 12, total due 500. " * 20, llm)
    assert not result.is_research_paper
    assert result.reason == "This is an invoice."


def test_scanned_pdf_is_rejected_without_calling_the_llm():
    llm = FakeLLM(None)
    result = check_research_paper("   \n  ", llm)
    assert not result.is_research_paper
    assert llm.prompts == []


def test_only_the_start_of_the_document_is_sent():
    llm = FakeLLM(PaperCheck(is_research_paper=True, reason="ok"))
    check_research_paper("a" * MAX_CHARS + "SECRET_ENDING", llm)
    assert "SECRET_ENDING" not in llm.prompts[0]


def test_pydantic_rejects_a_badly_formed_reply():
    with pytest.raises(ValidationError):
        PaperCheck.model_validate({"is_research_paper": "maybe", "reason": "not sure"})
