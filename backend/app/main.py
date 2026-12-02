from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.config import get_settings
from app.ingest import SUPPORTED, ingest_file
from app.rag import answer, suggest_questions

import logging
import time
import uuid

from fastapi import Request

app = FastAPI(title="Docs Assistant")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("docs_assistant")


@app.middleware("http")
async def log_requests(request: Request, call_next):
    request_id = request.headers.get("x-request-id", uuid.uuid4().hex[:8])
    start = time.perf_counter()
    response = await call_next(request)
    latency_ms = (time.perf_counter() - start) * 1000
    logger.info("request_id=%s method=%s path=%s status=%s latency_ms=%.0f",
                request_id, request.method, request.url.path, response.status_code, latency_ms)
    response.headers["x-request-id"] = request_id
    return response

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)
MAX_BYTES = 10 * 1024 * 1024  # 10 MB


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


@app.get("/health")
def health():
    """Return service liveness and the configured LLM model name.

    Response fields:
    - **status**: always ``"ok"`` when the service is running.
    - **llm_model**: the model name from settings (e.g. ``"gpt-4o-mini"``).
    """
    settings = get_settings()
    return {"status": "ok", "llm_model": settings.llm_model}


@app.post("/documents")
async def upload(file: UploadFile = File(...)):
    ext = Path(file.filename).suffix.lower()
    if ext not in SUPPORTED:
        raise HTTPException(400, f"Unsupported file type: {ext}")

    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File too large (max 10 MB)")

    dest = UPLOAD_DIR / Path(file.filename).name
    dest.write_bytes(data)

    try:
        chunks = ingest_file(dest)
    except ValueError as e:
        raise HTTPException(422, str(e))

    sample = "\n".join(c.page_content for c in chunks[:5])
    return {
        "file": dest.name,
        "chunks": len(chunks),
        "suggestions": suggest_questions(sample),
    }


@app.post("/ask")
def ask(req: AskRequest):
    return answer(req.question)  



