# Product

Docs Assistant is a RAG-based chat application that lets users upload documents and ask questions about them.

**Core flow:**
1. User uploads a PDF, TXT, or Markdown file (max 10 MB).
2. The backend extracts text, chunks it, embeds it, and stores it in ChromaDB. It then suggests 3 starter questions.
3. User asks a question. The backend retrieves the top 5 relevant chunks and sends them to GPT-4o-mini with a grounded prompt.
4. The answer includes inline citations (`[1]`, `[2]`). The UI shows only the sources actually cited, with file name, page number, and a hover snippet.
5. If the answer is not in the documents, the app says so rather than guessing.

**Guardrails:** file type allow-list, 10 MB size limit, scanned-PDF detection, question length validation (3–1000 chars), `temperature=0` to keep answers consistent.

**Access points:** UI at `http://localhost:8080`, API at `http://localhost:8000`, Swagger at `http://localhost:8000/docs`.
