"""Evaluate PaperQuery's retrieval and answers on questions.json.

Run from this folder, in order:
    python evaluate.py retrieval   # hit rate, MRR and speed. No LLM calls.
    python evaluate.py answers     # ask the real LLM every question, with each setting
    python evaluate.py ragas       # score the k=6 and reranked answers with Ragas (slow: free-tier limits)
    python evaluate.py report      # print all the scores

Everything is saved in results.json after each step, so a stopped run can be continued.
The Pinecone index is only read, never changed.
"""
import asyncio
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
SERVER = HERE.parent / "server"
sys.path.insert(0, str(SERVER))
load_dotenv(SERVER / ".env")

RESULTS = HERE / "results.json"
INDEX_NAME = "medicalindex-local"
K_VALUES = (3, 6)
SETTINGS = ("3", "6", "rerank")  # "rerank" is what the app does: fetch 20, rerank, keep 6
DEPTH = 20                       # how many chunks to fetch when looking for the rank
JUDGE_MODEL = "qwen/qwen3.8-27b"  # not the model that wrote the answers
RAGAS_KEYS = {"6": "ragas", "rerank": "ragas_rerank"}  # where each setting's scores are saved
NOT_FOUND = "couldn't find relevant information"

questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))


def load_results():
    return json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}


def save_results(results):
    RESULTS.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")


def normalize(text):
    return re.sub(r"\s+", " ", text).lower()


def rank_of_evidence(item, chunks):
    """Rank at which ALL the evidence has been seen. None if some of it is missing.

    evidence is a list of facts. Each fact is a list of alternative phrases.
    """
    chunks = [normalize(c) for c in chunks]
    ranks = []
    for alternatives in item["evidence"]:
        found = [i for i, c in enumerate(chunks, 1) if any(a in c for a in alternatives)]
        if not found:
            return None
        ranks.append(found[0])
    return max(ranks)


def run_retrieval():
    from langchain_community.embeddings import HuggingFaceEmbeddings
    from langchain_core.documents import Document
    from modules.reranker import FETCH_K, KEEP_K, rerank
    from pinecone import Pinecone

    embed_model = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
    index = Pinecone(api_key=os.environ["PINECONE_API_KEY"]).Index(INDEX_NAME)
    index.query(vector=embed_model.embed_query("warm up"), top_k=1)
    rerank("warm up", [Document(page_content="warm up")])

    results = load_results()
    for item in questions:
        # speed is timed with the app's own setting, k=6
        start = time.perf_counter()
        vector = embed_model.embed_query(item["question"])
        index.query(vector=vector, top_k=6, include_metadata=True)
        ms = (time.perf_counter() - start) * 1000

        matches = index.query(vector=vector, top_k=DEPTH, include_metadata=True)["matches"]
        chunks = [m["metadata"]["text"] for m in matches]
        entry = results.setdefault(str(item["id"]), {})
        entry["retrieval_ms"] = round(ms, 1)
        entry["chunks"] = chunks[: max(K_VALUES)]
        entry["sources"] = [Path(m["metadata"]["source"]).name for m in matches][: max(K_VALUES)]
        entry["rank"] = rank_of_evidence(item, chunks) if item["evidence"] else None

        docs = [Document(page_content=c) for c in chunks[:FETCH_K]]
        start = time.perf_counter()
        reranked = [d.page_content for d in rerank(item["question"], docs, keep=FETCH_K)]
        entry["rerank_ms"] = round((time.perf_counter() - start) * 1000, 1)
        entry["reranked_chunks"] = reranked[:KEEP_K]
        entry["reranked_rank"] = rank_of_evidence(item, reranked) if item["evidence"] else None
    save_results(results)


def chunks_for(entry, setting):
    return entry["reranked_chunks"] if setting == "rerank" else entry["chunks"][:int(setting)]


def run_answers():
    from langchain_core.documents import Document
    from langchain_core.retrievers import BaseRetriever
    from modules.llm import get_llm_chain

    class FixedRetriever(BaseRetriever):
        docs: list

        def _get_relevant_documents(self, query, **kwargs):
            return self.docs

    results = load_results()
    for item in questions:
        entry = results[str(item["id"])]
        answers = entry.setdefault("answers", {})
        for setting in SETTINGS:
            if setting in answers:
                continue
            docs = [Document(page_content=c) for c in chunks_for(entry, setting)]
            chain = get_llm_chain(FixedRetriever(docs=docs))
            answers[setting] = chain.invoke({"query": item["question"]})["result"]
            save_results(results)
            print(f"question {item['id']}, {setting}: done", flush=True)
            time.sleep(10)


async def score_all():
    from openai import AsyncOpenAI
    from ragas.embeddings import HuggingFaceEmbeddings
    from ragas.llms import llm_factory
    from ragas.metrics.collections import AnswerRelevancy, ContextRecall, Faithfulness

    client = AsyncOpenAI(
        api_key=os.environ["GROQ_API_KEY"],
        base_url="https://api.groq.com/openai/v1",
        max_retries=4,
    )
    embeddings = HuggingFaceEmbeddings(model="sentence-transformers/all-MiniLM-L6-v2")
    needed = {
        "faithfulness": ("user_input", "response", "retrieved_contexts"),
        "answer_relevancy": ("user_input", "response"),
        "context_recall": ("user_input", "retrieved_contexts", "reference"),
    }

    def make_metrics(**settings):
        llm = llm_factory(JUDGE_MODEL, client=client, temperature=0, **settings)
        return {
            "faithfulness": Faithfulness(llm=llm),
            "answer_relevancy": AnswerRelevancy(llm=llm, embeddings=embeddings),
            "context_recall": ContextRecall(llm=llm),
        }

    normal = make_metrics(max_tokens=4096)
    # Groq's free tier rejects a judge reply expected to pass 1,000 tokens.
    # Those are retried without the judge's "thinking" text, and noted in results.json.
    short = make_metrics(max_tokens=950, reasoning_effort="none")

    results = load_results()
    jobs = [(q, setting) for setting in RAGAS_KEYS for q in questions if q["answer"] is not None]
    for item, setting in jobs:          # Ragas needs a correct answer to compare with
        entry = results[str(item["id"])]
        scores = entry.setdefault(RAGAS_KEYS[setting], {})
        label = f"question {item['id']}, {setting}"
        fields = {
            "user_input": item["question"],
            "response": entry["answers"][setting],
            "retrieved_contexts": chunks_for(entry, setting),
            "reference": item["answer"],
        }
        for name in needed:
            if scores.get(name) is not None:
                continue
            inputs = {f: fields[f] for f in needed[name]}
            try:
                result = await normal[name].ascore(**inputs)
            except Exception:
                await asyncio.sleep(60)
                try:
                    result = await short[name].ascore(**inputs)
                    entry.setdefault("short_judge", []).append(f"{setting} {name}")
                except Exception as error:
                    print(f"{label}, {name}: FAILED {str(error)[:300]}", flush=True)
                    continue
            scores[name] = round(float(result.value), 3)
            save_results(results)
            print(f"{label}, {name}: {scores[name]}", flush=True)
            await asyncio.sleep(15)


def report():
    results = load_results()
    answerable = [q for q in questions if q["answer"] is not None]
    unanswerable = [q for q in questions if q["answer"] is None]
    get = lambda q: results[str(q["id"])]

    print(f"{len(answerable)} answerable and {len(unanswerable)} unanswerable questions\n")
    for title, rank_key, time_key in (
        ("vector search only", "rank", "retrieval_ms"),
        ("with reranking", "reranked_rank", "rerank_ms"),
    ):
        ranks = [get(q)[rank_key] for q in answerable]
        print(title)
        for k in (*K_VALUES, 10, DEPTH):
            hits = sum(r is not None and r <= k for r in ranks)
            print(f"  hit rate@{k}: {hits}/{len(ranks)} = {hits / len(ranks):.0%}")
        print(f"  MRR@{DEPTH}: {sum(1 / r for r in ranks if r) / len(ranks):.2f}")
        print(f"  time for this step, median: {statistics.median(get(q)[time_key] for q in questions):.0f} ms")
        print("  not in the top 6:", [(q["id"], r) for q, r in zip(answerable, ranks) if not r or r > 6])

    refused = lambda q, s: NOT_FOUND in get(q)["answers"][s].replace("’", "'").lower()
    for s in SETTINGS:
        if not all(s in get(q).get("answers", {}) for q in questions):
            continue
        wrong = [q["id"] for q in answerable if refused(q, s)]
        right = sum(refused(q, s) for q in unanswerable)
        print(f"\n{s}: said 'not found' on {len(wrong)}/{len(answerable)} answerable questions {wrong}")
        print(f"{s}: correctly said 'not found' on {right}/{len(unanswerable)} unanswerable questions")

    print()
    for setting, key in RAGAS_KEYS.items():
        for name in ("faithfulness", "answer_relevancy", "context_recall"):
            scores = [get(q)[key][name] for q in answerable if get(q).get(key, {}).get(name) is not None]
            if scores:
                print(f"ragas, {setting}, {name}: {statistics.mean(scores):.3f} (n={len(scores)})")


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "report"
    if step == "retrieval":
        run_retrieval()
    elif step == "answers":
        run_answers()
    elif step == "ragas":
        asyncio.run(score_all())
    report()
