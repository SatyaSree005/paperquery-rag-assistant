"""Rerank the chunks from Pinecone before the LLM sees them.

Vector search is fast but rough, so the app fetches FETCH_K chunks. A cross-encoder
then reads the question together with each chunk, and only the best KEEP_K are used.
"""
from functools import lru_cache

FETCH_K = 20
KEEP_K = 6


@lru_cache(maxsize=1)   # load the model once, on the first question
def get_reranker():
    from sentence_transformers import CrossEncoder   # imported here to keep startup fast

    return CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")


def rerank(question, docs, keep=KEEP_K):
    if not docs:
        return []
    scores = get_reranker().predict([(question, doc.page_content) for doc in docs])
    ranked = sorted(zip(scores, docs), key=lambda pair: pair[0], reverse=True)
    return [doc for _, doc in ranked[:keep]]
