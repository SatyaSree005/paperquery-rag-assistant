from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from middlewares.exception_handlers import catch_exception_middleware
from routes.upload_pdfs import router as upload_router
from routes.ask_question import router as ask_router
import metrics

app = FastAPI(title="PaperQuery API", description="API for PaperQuery - RAG-based Research Paper Assistant")

# CORS Setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)

# middleware exception handlers
app.middleware("http")(catch_exception_middleware)

# routers
# 1. upload pdfs documents
app.include_router(upload_router)
# 2. asking query
app.include_router(ask_router)

@app.get("/metrics")
async def get_metrics():
    return metrics.get_stats()