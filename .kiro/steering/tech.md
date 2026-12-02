# Tech Stack

## Backend
- **Language:** Python 3.11+
- **Framework:** FastAPI (with Starlette, Pydantic v2)
- **RAG / LLM:** LangChain (LCEL), LangChain-OpenAI, LangChain-Chroma
- **LLM:** GPT-4o-mini (`gpt-4o-mini`)
- **Embeddings:** `text-embedding-3-small`
- **Vector DB:** ChromaDB (embedded, file-backed at `backend/chroma_data/`)
- **PDF parsing:** pypdf (no langchain-community)
- **Config:** pydantic-settings loaded from `backend/.env`
- **ASGI server:** uvicorn

## Frontend
- **Framework:** Angular 21 (standalone components)
- **Language:** TypeScript 5.9
- **HTTP:** Angular `HttpClient` via a single `ApiService` — components never call `HttpClient` directly
- **Build:** Angular CLI (`ng build`), served by nginx in Docker
- **Package manager:** npm 10

## Infrastructure
- **Containerisation:** Docker Compose (two services: `backend`, `frontend`)
- **Reverse proxy:** nginx — serves Angular app and proxies `/api/*` → backend (single origin in production)
- **Volumes:** named Docker volumes for `chroma_data` and `uploads`

## Common Commands

### Docker (recommended)
```bash
cp backend/.env.example backend/.env   # add OPENAI_API_KEY
docker compose up --build              # builds both images and starts
```

### Backend (dev)
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate                 # Windows
pip install -r requirements.txt
uvicorn app.main:app --reload          # http://localhost:8000
```

### Frontend (dev)
```bash
cd frontend
npm install
npm start                              # http://localhost:4200, proxies /api to backend
```

### Tests
```bash
cd backend
pytest -v                              # no OpenAI calls; vector store and ingest are mocked
```

## Environment Variables (`backend/.env`)
| Variable | Description |
|---|---|
| `OPENAI_API_KEY` | Required. Fails fast at startup if missing. |
| `LLM_MODEL` | Defaults to `gpt-4o-mini` |
| `EMBEDDING_MODEL` | Defaults to `text-embedding-3-small` |
| `CHROMA_DIR` | Defaults to `chroma_data` |
