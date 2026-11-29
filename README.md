# Docs Assistant

Chat with your documents. Upload PDF, TXT or Markdown files, ask questions, and get answers grounded in your documents, with citations down to the page.

Built for the Newpage Solutions AI FDE assignment (Option 1: Chat With Your Docs).

- **Demo video:** [_<Loom link>_](https://www.loom.com/share/a6961ac3483848f48c739bdea93a91c4)
- **Screenshots:** see [Screenshots]!
[Upload with suggested questions](docs/screenshots/1-upload.png)
![Answer with citations](docs/screenshots/2-answer.png)
![Not found guardrail](docs/screenshots/3-not-found.png)
![Upload validation](docs/screenshots/4-error.png)
![API docs](docs/screenshots/5-swagger.png)

---

## Features

- Upload PDF / TXT / MD (max 10 MB)
- After upload, the app suggests 3 starter questions about the document
- Answers cite their sources (`[1]`, `[2]`), and the UI shows only the sources the answer actually used, with file name and page number (hover a chip to see the snippet)
- If the answer is not in the documents, the app says so instead of guessing
- Clear errors for unsupported files, files that are too large, and scanned PDFs with no text layer
- Request logging with request ID, latency, retrieval time, LLM time and token counts

---

## Quick setup

**Requirements:** Docker Desktop and an OpenAI API key.

```bash
git clone <repo-url>
cd docs-assistant
cp backend/.env.example backend/.env      # then put your OpenAI key in backend/.env
docker compose up --build
```

- App: http://localhost:8080
- API docs (Swagger): http://localhost:8000/docs

### Run without Docker (development)

Backend (Python 3.11+):
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Frontend (Node 20+):
```bash
cd frontend
npm install
npm start                          # http://localhost:4200, proxies /api to the backend
```

### Run tests

```bash
cd backend
pytest -v
```

The tests do not call OpenAI. The vector store and ingestion are mocked, so the tests are fast, free and can run in CI.

---

## Architecture

```mermaid
flowchart LR
    U[User / Browser] --> N[nginx<br/>Angular app]
    N -- /api/* --> B[FastAPI backend]

    subgraph Ingestion
      B --> L[Load PDF / TXT<br/>pypdf]
      L --> C[Chunk<br/>900 / 150 overlap]
      C --> E[Embed<br/>text-embedding-3-small]
      E --> V[(ChromaDB)]
    end

    subgraph Question answering
      B --> R[Retrieve top 5 chunks]
      V --> R
      R --> P[Grounded prompt<br/>+ numbered context]
      P --> G[GPT-4o-mini]
      G --> A[Answer + citations]
    end
```

**Flow**

1. **Upload:** `POST /documents` checks file type and size, extracts the text, splits it into chunks, embeds them and stores them in ChromaDB. It then generates 3 suggested questions from the start of the document.
2. **Ask:** `POST /ask` retrieves the 5 most similar chunks, numbers them, and sends them to GPT-4o-mini with a prompt that allows answers only from that context. The response contains the answer and the sources.
3. **UI:** Angular parses the `[n]` citations in the answer and shows only the sources that were actually cited.

In Docker, nginx serves the Angular app and forwards `/api/*` to the backend, so the browser talks to a single origin.

### API

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check (used by the Docker healthcheck) |
| POST | `/documents` | Upload a file → `{ file, chunks, suggestions }` |
| POST | `/ask` | `{ question }` → `{ answer, sources[] }` |

### Project structure

```
docs-assistant/
├── backend/
│   ├── app/
│   │   ├── config.py      # typed settings loaded from .env
│   │   ├── ingest.py      # load → chunk → embed → store
│   │   ├── rag.py         # retrieve → prompt → answer, suggested questions
│   │   └── main.py        # FastAPI routes, validation, request logging
│   ├── tests/             # pytest, no external calls
│   └── Dockerfile
├── frontend/
│   ├── src/app/
│   │   ├── core/api.service.ts   # typed API client
│   │   └── app.ts / app.html     # upload panel + chat
│   ├── nginx.conf
│   └── Dockerfile
└── docker-compose.yml
```

---

## RAG / LLM approach and decisions

**Vector DB: ChromaDB.**
I chose ChromaDB because I already used it in my EPF Mitra project. It runs inside the container with no extra server. If pure embedding search doesn't reach the quality goal, I can move to hybrid search. In EPF Mitra I added BM25 keyword search myself and merged the results with RRF.

**Chunking: 900 characters, 150 overlap.**
A large chunk size consumes more tokens per query. A small chunk size dilutes the results, because the context gets split apart. I tried 500 with 80 overlap, but the results didn't reach our goal, so I settled on 900 with 150 overlap.

**LLM: GPT-4o-mini. Embeddings: text-embedding-3-small.**
The model only answers from the retrieved sources, so GPT-4o-mini is enough. We don't need the latest, most powerful model for this, and it's cost-effective. text-embedding-3-small is cheaper than the large version and good enough for document Q&A.

**Guardrail: "not found" instead of guessing.**
The "not found" answer reduces hallucinations. If we let the model answer anyway, it will invent answers based on the user's question. The prompt also tells the model not to use outside knowledge, and `temperature=0` keeps answers consistent.

**Other guardrails**
- File type allow-list (PDF, TXT, MD) and a 10 MB size limit
- Scanned PDFs with no text layer are rejected with a clear message instead of failing silently
- Question length validated (3–1000 characters)

**Orchestration: LangChain**
Used for the prompt template, the OpenAI chat and embedding clients, the text splitter and the Chroma integration. The prompt and model are composed with LCEL (`PROMPT | llm`).

**Observability**
Every request is logged with a request ID, path, status and latency. Every question also logs the number of chunks retrieved, retrieval time, LLM time, input and output tokens, and whether the answer was "not found". In testing, the LLM call took about 2.8 s of the 3.2 s total, which is why streaming is first on my list below.

---

## Key technical decisions

- **Removed `langchain-community`.** A deprecation warning in the test run showed the package is being sunset. Reading PDFs directly with `pypdf` is about 10 lines and removes a dependency.
- **Tests don't call OpenAI.** External calls are mocked, so tests are fast, free and repeatable.
- **Reject scanned PDFs clearly** instead of adding OCR in this version. A silent "0 chunks" would confuse the user.
- **Suggested questions after upload,** so the user knows the document was processed and how to start.
- **Only cited sources are shown** in the UI, not all 5 retrieved chunks, so citations stay meaningful.
- **Single origin in Docker:** nginx proxies `/api` to the backend, so production doesn't depend on CORS.

---

## Engineering standards

**Followed**
- Secrets only in `.env` (git-ignored); `.env.example` documents what is needed
- Typed config in one place (`pydantic-settings`); the app fails fast at startup if the API key is missing
- Pinned dependencies (`requirements.txt`)
- API tests for health, upload guardrails, input validation and the "not found" path
- Typed API client in Angular; components never call `HttpClient` directly
- Docker Compose with a healthcheck and named volumes for the vector DB and uploads
- Small, descriptive commits

**Skipped (time)**
- No frontend tests
- No CI pipeline
- No authentication or rate limiting on the API
- No eval set for answer quality (I built one for EPF Mitra and would add one here)
- One shared document collection; there are no per-user collections and no way to delete a document

---

## Productionizing on Azure

I would first get the Azure OpenAI platform details for each environment: dev, UAT and prod. Then I would request access to equivalent models for my RAG and put them in environment-specific config. Next, I'd get Azure Blob Storage to store the uploaded files, and GitHub access to commit the RAG pipeline and test code. I would run the pipeline in dev and run evals there. Only if the eval results meet expectations would I promote to the next environment.

- **Vector DB:** Azure AI Search. It's an integrated service, good for enterprise applications, and the data doesn't move out of our environment.
- **Hosting:** Azure Container Apps.
- **Security:** the app would run inside Azure and be accessible only through the closed network (VPN).

---

## How I used AI tools

I used Claude as a coding assistant. I had my own plan for the application and asked for help when I needed it, mostly for code. Claude suggested options with trade-offs, and I made the decisions.

**Do's**
- Use AI support while coding, because it codes faster than us.
- Use AI support for debugging. It usually finds the root cause quickly.

**Don'ts**
- Don't give AI full control from scratch to deployment. If we want to change something midway, it costs more time and tokens. I use AI as an assistant, not the driver.

---

## What I'd do with more time

- **OCR for scanned PDFs.** The current version doesn't handle them.
- **Streaming with server-sent events,** so users see the answer as it's generated instead of waiting for the full response.

---

## Screenshots

![Upload with suggested questions](docs/screenshots/1-upload.png)
![Answer with citations](docs/screenshots/2-answer.png)
![Not found guardrail](docs/screenshots/3-not-found.png)
![Upload validation](docs/screenshots/4-error.png)
![API docs](docs/screenshots/5-swagger.png)