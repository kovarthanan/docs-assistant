# Project Structure

```
docs-assistant/
├── backend/
│   ├── app/
│   │   ├── config.py       # Typed settings via pydantic-settings; loaded once with @lru_cache
│   │   ├── ingest.py       # Load → chunk (900 chars / 150 overlap) → embed → store in ChromaDB
│   │   ├── rag.py          # Retrieve top 5 chunks → grounded prompt → GPT-4o-mini → answer + citations
│   │   └── main.py         # FastAPI routes, file validation, request logging middleware
│   ├── tests/
│   │   ├── conftest.py     # Shared fixtures; mocks vector store and ingest
│   │   └── test_api.py     # API-level tests (health, upload guardrails, ask validation)
│   ├── uploads/            # Uploaded files (git-ignored, Docker volume in prod)
│   ├── chroma_data/        # ChromaDB persistence (git-ignored, Docker volume in prod)
│   ├── .env                # Secrets — never commit (see .env.example)
│   ├── .env.example        # Documents required env vars
│   ├── requirements.txt    # Pinned dependencies
│   └── Dockerfile
├── frontend/
│   ├── src/app/
│   │   ├── core/
│   │   │   └── api.service.ts   # Typed API client; only place that calls HttpClient
│   │   ├── app.ts               # Root component (upload panel + chat UI)
│   │   ├── app.html             # Root template
│   │   └── app.config.ts        # Angular app configuration
│   ├── nginx.conf               # Serves SPA and proxies /api/* to backend
│   └── Dockerfile
├── docs/screenshots/       # README screenshots
├── docker-compose.yml      # Orchestrates backend + frontend; named volumes
└── README.md
```

## Conventions

- **Backend modules are single-responsibility:** `config.py` owns settings, `ingest.py` owns the ingestion pipeline, `rag.py` owns retrieval and answering, `main.py` owns HTTP concerns only.
- **Settings are never imported directly;** always use `get_settings()` so the `@lru_cache` is respected.
- **All API types are defined in `api.service.ts`** (`Source`, `AskResponse`, `UploadResponse`). Add new API shapes there.
- **Tests mock external dependencies** (OpenAI, ChromaDB). No test should make real network calls.
- **Secrets stay in `.env`.** The app raises at startup if `OPENAI_API_KEY` is absent.
- **Chunking parameters** (size 900, overlap 150) live in `ingest.py`. Change them there if tuning retrieval quality.
