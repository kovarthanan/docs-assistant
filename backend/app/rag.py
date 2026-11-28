from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from app.config import get_settings
from app.ingest import get_vectorstore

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
    docs = get_vectorstore().similarity_search(question, k=TOP_K)
    if not docs:
        return {"answer": NOT_FOUND, "sources": []}

    llm = ChatOpenAI(model=s.llm_model, api_key=s.openai_api_key, temperature=0)
    result = (PROMPT | llm).invoke({"context": _format(docs), "question": question})

    sources = [
        {"id": i, "source": d.metadata.get("source"), "page": _page(d),
         "snippet": d.page_content[:200]}
        for i, d in enumerate(docs, 1)
    ]
    return {"answer": result.content, "sources": sources}