from langchain_core.prompts import PromptTemplate
from langchain_classic.chains import RetrievalQA
from langchain_groq import ChatGroq
import os
from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

def get_llm_chain(retriever):
    llm = ChatGroq(
        groq_api_key=GROQ_API_KEY,
        model_name="openai/gpt-oss-120b"
    )

    prompt = PromptTemplate(
        input_variables=["context", "question"],
        template="""
You are **PaperQuery**, an AI-powered assistant that helps users understand and query research papers.

Your job is to provide clear, accurate, and helpful responses based **only on the provided context from uploaded research papers**.

---

🔍 **Context**:
{context}

🙋‍♂️ **User Question**:
{question}

---

💬 **Answer**:
- Respond in a precise, technical, and factual tone appropriate for research discussion.
- Cite specific terms, model names, or findings from the context when relevant.
- If the context does not contain the answer, say: "I'm sorry, but I couldn't find relevant information in the provided documents."
- Do NOT make up facts, citations, or paper details.
"""
    )

    return RetrievalQA.from_chain_type(
        llm=llm,
        chain_type="stuff",
        retriever=retriever,
        chain_type_kwargs={"prompt": prompt},
        return_source_documents=True
    )