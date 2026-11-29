from fastapi.testclient import TestClient

from app import main, rag
from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_rejects_unsupported_file_type():
    r = client.post("/documents", files={"file": ("notes.exe", b"data")})
    assert r.status_code == 400


def test_rejects_file_too_large(monkeypatch):
    monkeypatch.setattr(main, "MAX_BYTES", 10)
    r = client.post("/documents", files={"file": ("a.txt", b"x" * 11)})
    assert r.status_code == 413


def test_scanned_pdf_returns_422(monkeypatch):
    def fake_ingest(path):
        raise ValueError("No text found")

    monkeypatch.setattr(main, "ingest_file", fake_ingest)
    r = client.post("/documents", files={"file": ("scan.pdf", b"%PDF")})
    assert r.status_code == 422


def test_ask_rejects_short_question():
    r = client.post("/ask", json={"question": "hi"})
    assert r.status_code == 422


def test_ask_returns_not_found_when_no_documents(monkeypatch):
    class EmptyStore:
        def similarity_search(self, query, k):
            return []

    monkeypatch.setattr(rag, "get_vectorstore", lambda: EmptyStore())
    r = client.post("/ask", json={"question": "What is the refund policy?"})
    assert r.json()["answer"] == rag.NOT_FOUND