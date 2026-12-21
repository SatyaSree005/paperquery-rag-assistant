# Evaluation

28 questions about one paper (GraphCare, 28 pages, 597 chunks). 24 have an answer in the paper and 4 do not.
Measured against the live Pinecone index, with the app's own prompt and LLM (`gpt-oss-120b`): k=3 and k=6 on 12 Dec 2026, reranking on 21 Dec 2026.

## Results

| | k=3 | k=6 | Fetch 20, rerank, keep 6 (used by the app) |
|---|---|---|---|
| Hit rate: the chunks containing the answer reached the LLM | 15/24 = 62% | 16/24 = 67% | 19/24 = 79% |
| MRR@20 | 0.44 | 0.44 | 0.71 |
| Correct answers, checked by reading them | 15/24 | 16/24 | 19/24 |
| Incomplete answers | 3 | 2 | 1 |
| "Not found" although the paper has the answer | 6 | 4 | 4 |
| Wrong answers | 0 | 2 | 0 |
| "Not found" on the 4 unanswerable questions | 4/4 | 4/4 | 4/4 |

Retrieval takes about 0.9 s (median of embedding the question plus the Pinecone query, model already loaded).
Reranking 20 chunks adds about 0.7 s (median, laptop CPU). It took 1.6 s in another run on battery.

Ragas scores at k=6, **before reranking was added**, judged by `qwen3.8-27b`. **Provisional:** the free-tier daily limit stopped the run with
9 of 72 scores missing.

| Faithfulness | Answer relevancy | Context recall |
|---|---|---|
| 0.84 (19 of 24 questions) | 0.70 (21 of 24) | 0.72 (23 of 24) |

## What this shows

1. **Raising k from 3 to 6 barely helped.** It fixed one question (22). On two others (16, 24) the LLM stopped saying "not found" and answered wrongly.
2. **Reranking helped more.** It moved the answer into the top 6 for three questions (1, 3, 16) and pushed none out. All three answers are now correct, and question 16 was a confident wrong answer before.
3. **Retrieval is still the weak part.** Of the 5 misses left, 2 have their answer in the 20 fetched chunks but ranked too low (2, 10), and 3 are not in the 20 at all (7, 23, 24).
   Reranking cannot find what the first search missed, so these need query expansion or hybrid search.
4. **The "say not found" rule is not enough on its own.** At k=6, with no useful chunk, the LLM refused 4 times but also gave 2 incomplete and 2 wrong answers.

## Limits

- One paper and 24 answerable questions, so a difference of one question means very little.
- The questions were drafted with an AI assistant from the paper's text, so they may be easier than real users' questions.
- The evidence labels of questions 5, 12 and 19 were corrected after reading the retrieved chunks, because the paper states those answers in more than one place.
  Before the corrections the hit rates were 50% (k=3) and 58% (k=6).
- Each setting was run once, and the LLM does not give exactly the same answer every time.
- Question 24 at k=3 is counted as "not found" because it ends that way, but its first half also named one model wrongly.
- Ragas is noisy on "not found" replies: it gave two of them a faithfulness of 1.0 and two of them 0.0.

## Run it

Needs Python 3.12 (Ragas does not install on 3.14) and the keys in `server/.env`.

```bash
cd evaluation
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python evaluate.py retrieval   # about 3 minutes, no LLM calls
python evaluate.py answers     # about 7 minutes for each setting
python evaluate.py ragas       # about 40 minutes for each setting; run again to fill in missing scores
python evaluate.py report
```
