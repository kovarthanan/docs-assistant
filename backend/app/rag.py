from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from app.config import get_settings
from app.ingest import get_vectorstore

import logging
import time

logger = logging.getLogger("docs_assistant.rag")

TOP_K = 5
NOT_FOUND = "I couldn't find this in the uploaded documents."

PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "Answer the question using ONLY the context below. "
     f'If the answer is not in the context, reply exactly: "{NOT_FOUND}" '
     "Cite sources inline like [1], [2] using the context numbers.\n\n"
     "Context:\n{context}"),
    ("human", "{question}"),
])


def _page(doc) -> int | None:
    page = doc.metadata.get("page")
    return page + 1 if page is not None else None


def _format(docs) -> str:
    return "\n\n".join(
        f"[{i}] ({d.metadata.get('source')}, page {_page(d)})\n{d.page_content}"
        for i, d in enumerate(docs, 1)
    )


def answer(question: str) -> dict:
    s = get_settings()
    t0 = time.perf_counter()
    docs = get_vectorstore().similarity_search(question, k=TOP_K)
    retrieval_ms = (time.perf_counter() - t0) * 1000
    if not docs:
        logger.info("retrieved=0 retrieval_ms=%.0f not_found=True", retrieval_ms)
        return {"answer": NOT_FOUND, "sources": []}

    llm = ChatOpenAI(model=s.llm_model, api_key=s.openai_api_key, temperature=0)
    t1 = time.perf_counter()
    result = (PROMPT | llm).invoke({"context": _format(docs), "question": question})
    llm_ms = (time.perf_counter() - t1) * 1000

    usage = result.usage_metadata or {}
    logger.info("retrieved=%d retrieval_ms=%.0f llm_ms=%.0f input_tokens=%s output_tokens=%s not_found=%s",
                len(docs), retrieval_ms, llm_ms, usage.get("input_tokens"),
                usage.get("output_tokens"), result.content.strip() == NOT_FOUND)

    sources = [
        {"id": i, "source": d.metadata.get("source"), "page": _page(d),
         "snippet": d.page_content[:200]}
        for i, d in enumerate(docs, 1)
    ]
    return {"answer": result.content, "sources": sources}


def suggest_questions(text: str) -> list[str]:
    """Generate 3 starter questions from the start of a document."""
    s = get_settings()
    llm = ChatOpenAI(model=s.llm_model, api_key=s.openai_api_key, temperature=0.3)
    prompt = ("Read this document excerpt and write 3 short questions a user could ask "
              "about it. One per line, no numbering.\n\n" + text[:4000])
    try:
        lines = llm.invoke(prompt).content.splitlines()
        return [l.strip("-• ").strip() for l in lines if l.strip()][:3]
    except Exception:
        return []  # suggestions are optional; never fail the upload