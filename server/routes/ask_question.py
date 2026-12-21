from fastapi import APIRouter, Form
from fastapi.responses import JSONResponse
from modules.llm import get_llm_chain
from modules.query_handlers import query_chain
from modules.reranker import FETCH_K, rerank
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_community.embeddings import HuggingFaceEmbeddings
from pinecone import Pinecone
from pydantic import Field
from typing import List, Optional
from logger import logger
import os
import time
import metrics

router = APIRouter()

@router.post("/ask/")
async def ask_question(question: str = Form(...)):
    try:
        logger.info(f"user query: {question}")
        start_time = time.time()
        pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
        index = pc.Index("medicalindex-local")
        embed_model = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
        embedded_query = embed_model.embed_query(question)
        res = index.query(vector=embedded_query, top_k=FETCH_K, include_metadata=True)
        docs = [
            Document(
                page_content=match["metadata"].get("text", ""),
                metadata=match["metadata"]
            ) for match in res["matches"]
        ]
        docs = rerank(question, docs)
        class SimpleRetriever(BaseRetriever):
            tags: Optional[List[str]] = Field(default_factory=list)
            metadata: Optional[dict] = Field(default_factory=dict)
            def __init__(self, documents: List[Document]):
                super().__init__()
                self._docs = documents
            def _get_relevant_documents(self, query: str) -> List[Document]:
                return self._docs
        retriever = SimpleRetriever(docs)
        chain = get_llm_chain(retriever)
        result = query_chain(chain, question)
        latency_ms = (time.time() - start_time) * 1000
        metrics.record_request(latency_ms, input_tokens=len(question)//4, output_tokens=len(result.get("response",""))//4)
        result["latency_ms"] = round(latency_ms, 1)
        logger.info("query successful")
        return result
    except Exception as e:
        logger.exception("Error processing question")
        return JSONResponse(status_code=500, content={"error": str(e)})