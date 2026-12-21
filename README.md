# PaperQuery — RAG-based Research Paper Assistant

A Retrieval-Augmented Generation (RAG) system that lets you upload research papers (PDFs) and ask questions about them, with answers grounded in and cited back to the actual source documents.

## Architecture
``` PDF Upload -> Chunking -> Local Embeddings -> Pinecone Vector Store | User Question -> Embed Query -> Retrieve 20 chunks -> Rerank, keep best 6 -> Groq LLM -> Grounded Answer + Sources ```

## Tech Stack

| Component | Technology | Why |
|---|---|---|
| LLM | Groq (openai/gpt-oss-120b) | Free tier, fast inference |
| Embeddings | sentence-transformers (all-MiniLM-L6-v2) | Runs fully locally — no external API dependency, no rate limits, no signup needed for this component |
| Vector DB | Pinecone | Free tier, managed vector search |
| Reranker | Local cross-encoder (ms-marco-MiniLM-L-6-v2) | Reads the question with each of the 20 chunks and keeps the best 6 for the LLM |
| Backend | FastAPI | REST API for upload/query |
| Frontend | Streamlit | Simple chat interface |
| Guardrail | Groq LLM + Pydantic check on upload | Keeps letters, invoices and other non-papers out of the index |
| Observability | Custom `/metrics` endpoint (p50/p95 latency, cost tracking) | Lightweight production-style monitoring |

## Key Design Decisions

- **Local embeddings over cloud API**: Originally used Google's embedding API, but switched to a local `sentence-transformers` model to remove an external dependency and avoid instability from Google's API key format migration. This also means document embedding works with zero API rate limits.
- **Grounded, source-cited answers**: The system prompt explicitly restricts the model to answering only from retrieved context, and the UI displays which document each answer was sourced from — reducing hallucination risk and making answers verifiable.

- **Input guardrail**: Before a PDF is embedded, the LLM reads its first 3,000 characters and returns a Pydantic-validated yes/no on whether it is a research paper. Rejected files are not embedded or stored, and the UI shows the reason.

## Evaluation

Tested on 28 questions about one paper. Full results, limits and instructions: [evaluation/README.md](evaluation/README.md).

| | k=3 | k=6 | Fetch 20, rerank, keep 6 (the app) |
|---|---|---|---|
| Hit rate (answer chunks reach the LLM) | 15/24 = 62% | 16/24 = 67% | 19/24 = 79% |
| Correct answers | 15/24 | 16/24 | 19/24 |
| Wrong answers | 0 | 2 | 0 |
| "Not found" on unanswerable questions | 4/4 | 4/4 | 4/4 |

Raising `top_k` barely helped, and reranking helped more. The questions still missed need a better first search (query expansion, hybrid search).

## Development Notes

- Initial testing with `top_k=3` (chunks retrieved per query) missed some valid answers present in the source document — e.g., a multi-part question about model architectures returned "not found" despite the answer being in the paper.
- Increasing `top_k` to 6 resolved that question. The later 24-question test above showed only a small gain overall.
- **Observability**: Added a `/metrics` endpoint tracking p50/p95 latency and estimated cost per request. Over an initial sample of 7 requests during development, p50 latency was ~25.4s and p95 was ~34.4s, with average cost of ~$0.00027 per query. Note: sample size is small (development-scale testing, not a load test); a production deployment would need a larger sample and persistent metrics storage (e.g., Prometheus) for statistically meaningful percentiles.

## Setup

```bash
cd server
python -m venv venv
venv\Scripts\activate     # Windows
pip install -r requirements.txt

cp .env.example .env
# Add your free API keys:
# - GROQ_API_KEY from console.groq.com
# - PINECONE_API_KEY from pinecone.io

uvicorn main:app --reload --port 8000
```

In a second terminal:
```bash
cd client
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## API Endpoints

- `POST /upload_pdfs/` — upload and index PDF documents
- `POST /ask/` — ask a question against indexed documents
- `GET /metrics` — view latency (p50/p95) and cost statistics

## Known Limitations

- Retrieval quality depends on chunk size/overlap and `top_k`; very specific or multi-hop questions across document sections occasionally require tuning to retrieve the right context.
- Free-tier API rate limits apply (Groq, Pinecone) — sufficient for demo/portfolio use, not production scale.
- Deployment memory limit: Render's free tier (512MB) is insufficient for sentence-transformers' memory footprint under load, causing /ask/ crashes. Runs correctly locally with Docker; production would need a higher-memory tier or lighter embedding approach.