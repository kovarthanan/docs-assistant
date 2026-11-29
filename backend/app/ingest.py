from pathlib import Path

from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import get_settings

SUPPORTED = {".pdf", ".txt", ".md"}


def get_vectorstore() -> Chroma:
    s = get_settings()
    return Chroma(
        collection_name="docs",
        embedding_function=OpenAIEmbeddings(model=s.embedding_model, api_key=s.openai_api_key),
        persist_directory=s.chroma_dir,
    )


def ingest_file(path: Path) -> list:
    """Load a file, split it into chunks, embed and store them. Returns the chunks."""
    ext = path.suffix.lower()
    loader = PyPDFLoader(str(path)) if ext == ".pdf" else TextLoader(str(path), encoding="utf-8")
    docs = loader.load()

    if ext == ".pdf" and sum(len(d.page_content.strip()) for d in docs) < 50:
        raise ValueError("No text found. This may be a scanned PDF; OCR is not supported yet.")

    for d in docs:
        d.metadata["source"] = path.name

    splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=150)
    chunks = splitter.split_documents(docs)
    if chunks:
        get_vectorstore().add_documents(chunks)
    return chunks