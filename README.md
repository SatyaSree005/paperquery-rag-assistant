# PaperQuery — RAG-based Research Paper Assistant

A Retrieval-Augmented Generation (RAG) system that lets you upload research papers (PDFs) and ask questions about them, with answers grounded in and cited back to the actual source documents.

## Architecture
``` PDF Upload -> Chunking -> Local Embeddings -> Pinecone Vector Store | User Question -> Embed Query -> Retrieve top-k chunks -> Groq LLM -> Grounded Answer + Sources ```

## Tech Stack

| Component | Technology | Why |
|---|---|---|
| LLM | Groq (openai/gpt-oss-120b) | Free tier, fast inference |
| Embeddings | sentence-transformers (all-MiniLM-L6-v2) | Runs fully locally — no external API dependency, no rate limits, no signup needed for this component |
| Vector DB | Pinecone | Free tier, managed vector search |
| Backend | FastAPI | REST API for upload/query |
| Frontend | Streamlit | Simple chat interface |
| Observability | Custom `/metrics` endpoint (p50/p95 latency, cost tracking) | Lightweight production-style monitoring |

## Key Design Decisions

- **Local embeddings over cloud API**: Originally used Google's embedding API, but switched to a local `sentence-transformers` model to remove an external dependency and avoid instability from Google's API key format migration. This also means document embedding works with zero API rate limits.
- **Grounded, source-cited answers**: The system prompt explicitly restricts the model to answering only from retrieved context, and the UI displays which document each answer was sourced from — reducing hallucination risk and making answers verifiable.

## Evaluation Notes

- Initial testing with `top_k=3` (chunks retrieved per query) missed some valid answers present in the source document — e.g., a multi-part question about model architectures returned "not found" despite the answer being in the paper.
- Increasing `top_k` to 6 resolved this, correctly retrieving and citing a complete, accurate answer. This suggests retrieval depth is a more significant lever than model choice for multi-part technical questions.
- Source citation confirms every answer traces back to the correct uploaded document.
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