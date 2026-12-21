# Evaluation

28 questions about one paper (GraphCare, 28 pages, 597 chunks). 24 have an answer in the paper and 4 do not.
Measured on 12 Dec 2026 against the live Pinecone index, with the app's own prompt and LLM (`gpt-oss-120b`).

## Results

| | k=3 | k=6 (used by the app) |
|---|---|---|
| Hit rate: the chunks containing the answer were retrieved | 15/24 = 62% | 16/24 = 67% |
| Correct answers, checked by reading them | 15/24 | 16/24 |
| Incomplete answers | 3 | 2 |
| "Not found" although the paper has the answer | 6 | 4 |
| Wrong answers | 0 | 2 |
| "Not found" on the 4 unanswerable questions | 4/4 | 4/4 |

Retrieval takes about 0.9 s (median of embedding the question plus the Pinecone query, model already loaded).

Ragas scores at k=6, judged by `qwen3.8-27b`. **Provisional:** the free-tier daily limit stopped the run with
9 of 72 scores missing.

| Faithfulness | Answer relevancy | Context recall |
|---|---|---|
| 0.84 (19 of 24 questions) | 0.70 (21 of 24) | 0.72 (23 of 24) |

## What this shows

1. **Raising k from 3 to 6 barely helped.** It fixed one question (22). On two others (16, 24) the LLM stopped saying "not found" and answered wrongly.
2. **Retrieval is the weak part.** Of the 8 misses at k=6, 5 have their answer ranked 7th to 20th and 3 are not in the top 20.
   Reranking might fix the first group. The second group needs a better search (query expansion, hybrid search).
3. **The "say not found" rule is not enough.** With no useful chunk, the LLM refused 4 times, but also gave 2 incomplete and 2 wrong answers.

## Limits

- One paper and 24 answerable questions, so a difference of one question means very little.
- The questions were drafted with an AI assistant from the paper's text, so they may be easier than real users' questions.
- The evidence labels of questions 5, 12 and 19 were corrected after reading the retrieved chunks, because the paper states those answers in more than one place.
  Before the corrections the hit rates were 50% (k=3) and 58% (k=6).
- Question 24 at k=3 is counted as "not found" because it ends that way, but its first half also named one model wrongly.
- Ragas is noisy on "not found" replies: it gave two of them a faithfulness of 1.0 and two of them 0.0.

## Run it

Needs Python 3.12 (Ragas does not install on 3.14) and the keys in `server/.env`.

```bash
cd evaluation
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python evaluate.py retrieval   # about 1 minute, no LLM calls
python evaluate.py answers     # about 15 minutes
python evaluate.py ragas       # about 40 minutes; run again to fill in missing scores
python evaluate.py report
```
