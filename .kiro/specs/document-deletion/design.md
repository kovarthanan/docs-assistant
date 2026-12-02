# Design Document

## Overview

This document describes the technical design for adding document deletion to the Docs Assistant application. The feature introduces:

1. **Anonymous session identity** — a server-signed cookie that ties uploaded documents to a browser session without requiring login.
2. **Per-owner file storage** — files stored at `uploads/<owner_id>/<document_id>.<ext>` so each session's documents are fully isolated.
3. **Document listing** — `GET /documents` returns the authenticated user's documents.
4. **Document deletion** — `DELETE /documents/{document_id}` atomically removes ChromaDB chunks then the file.
5. **Ownership-scoped RAG** — the retrieval pipeline filters chunks by `owner_id` so answers only draw on that session's documents.
6. **TTL cleanup** — a background task deletes documents older than 24 hours.
7. **Legacy migration** — documents uploaded before this change are moved to `uploads/admin/` at startup.

The design reuses every existing module (`config.py`, `ingest.py`, `rag.py`, `main.py`, `api.service.ts`, `app.ts`) and extends them with the minimum required changes. A new `app/deletion.py` module isolates the two-phase delete logic (chunks first, then file).

---

## Architecture

```mermaid
graph TD
    Browser["Browser (Angular 21)"]
    Nginx["nginx (port 8080)"]
    FastAPI["FastAPI (port 8000)"]
    Chroma["ChromaDB\n(chroma_data/)"]
    FS["Filesystem\n(uploads/)"]
    OpenAI["OpenAI API"]
    TTL["TTL Background Task\n(asyncio, every 10 min)"]

    Browser -->|"/api/*"| Nginx
    Nginx -->|"proxy_pass"| FastAPI
    FastAPI --> Chroma
    FastAPI --> FS
    FastAPI --> OpenAI
    TTL --> Chroma
    TTL --> FS
```

### Request flow with session cookie

```mermaid
sequenceDiagram
    participant B as Browser
    participant M as SessionMiddleware
    participant H as Route Handler
    participant FS as Filesystem
    participant C as ChromaDB

    Note over B,M: First visit — no cookie
    B->>M: Any request (no cookie)
    M->>M: Generate UUID v4 owner_id
    M->>M: Sign cookie with SESSION_SECRET
    M->>H: Request + owner_id context
    H-->>B: Response + Set-Cookie: session=<signed>

    Note over B,M: Subsequent requests
    B->>M: Request + Cookie: session=<signed>
    M->>M: Verify signature
    M->>H: Request + owner_id context
    H->>FS: Operations scoped to uploads/<owner_id>/
    H->>C: Queries filtered by owner_id
    H-->>B: Response
```

### Upload flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as POST /documents
    participant Ingest as ingest.py
    participant FS as Filesystem
    participant C as ChromaDB

    B->>API: POST /documents (file, session cookie)
    API->>API: Validate extension, size
    API->>API: Generate document_id (UUID v4)
    API->>FS: Write uploads/<owner_id>/<document_id>.<ext>
    API->>Ingest: ingest_file(path, document_id, owner_id)
    Ingest->>Ingest: Load + split into chunks
    Ingest->>Ingest: Set metadata: source=document_id, owner_id, uploaded_at
    Ingest->>C: add_documents(chunks)
    API-->>B: {document_id, file, chunks, suggestions}
```

### Delete flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as DELETE /documents/{id}
    participant Del as deletion.py
    participant C as ChromaDB
    participant FS as Filesystem

    B->>API: DELETE /documents/{document_id} (session cookie)
    API->>API: Validate UUID format
    API->>API: Resolve canonical path, verify under uploads/<owner_id>/
    API->>Del: delete_document(document_id, owner_id, upload_dir)
    Del->>C: where(source=document_id, owner_id=owner_id) → chunk IDs
    Del->>C: delete(ids=[...])  — single batch call
    C-->>Del: OK
    Del->>FS: unlink(uploads/<owner_id>/<document_id>.<ext>)
    FS-->>Del: OK
    Del-->>API: {filename, chunks_removed}
    API-->>B: 200 {document_id, filename, chunks_removed}
```

### TTL cleanup flow

```mermaid
sequenceDiagram
    participant T as TTL Task (asyncio)
    participant FS as Filesystem
    participant Del as deletion.py
    participant C as ChromaDB

    loop Every 10 minutes
        T->>FS: Scan uploads/*/  (all owner dirs)
        T->>T: Filter files where uploaded_at < now - 24h
        loop Per expired document
            T->>Del: delete_document(document_id, owner_id, upload_dir)
            Del->>C: delete chunks (batch)
            Del->>FS: unlink file
            T->>T: Log success or ERROR (continue on failure)
        end
    end
```

---

## Components and Interfaces

### Backend modules

| Module | Responsibility | Changes |
|---|---|---|
| `app/config.py` | Typed settings, fail-fast validation | Add `session_secret: str`, `ttl_hours: int = 24` |
| `app/ingest.py` | Load → chunk → embed → store | Extend `ingest_file` signature; add `document_id`, `owner_id`, `uploaded_at` to chunk metadata |
| `app/rag.py` | Retrieve chunks → answer | Add `owner_id` filter to `similarity_search` call |
| `app/deletion.py` | Two-phase chunk+file deletion | **New module** |
| `app/migration.py` | One-time legacy file migration | **New module** |
| `app/main.py` | HTTP routes, middleware, lifespan | Add session middleware, new routes, lifespan startup tasks |

### New module: `app/deletion.py`

```python
class VectorstoreDeletionError(Exception): ...
class FilesystemDeletionError(Exception): ...

def delete_document(
    document_id: str,
    owner_id: str,
    upload_dir: Path,
) -> dict:
    """
    1. Query Chroma for chunk IDs where source=document_id AND owner_id=owner_id.
    2. Delete those IDs in a single batch call.
    3. Delete the file from the filesystem.
    Returns {"filename": str, "chunks_removed": int}.
    Raises VectorstoreDeletionError if step 2 fails (file untouched).
    Raises FilesystemDeletionError if step 3 fails (chunks already gone — logs inconsistency).
    """
```

### New module: `app/migration.py`

```python
def migrate_legacy_documents(upload_dir: Path) -> None:
    """
    Runs once at startup.
    Finds flat files in upload_dir/*.{pdf,txt,md}, assigns owner_id="admin",
    moves each to upload_dir/admin/<uuid>.<ext>, and updates Chroma metadata.
    Logs migrated/failed counts at INFO/ERROR.
    """
```

### Session middleware (`app/main.py`)

Implemented as a FastAPI dependency `get_owner_id(request, response)` rather than Starlette middleware, so the cookie is set on the actual response object per route:

```python
def get_owner_id(request: Request, response: Response) -> str:
    """
    Read session cookie. Verify HMAC signature via itsdangerous.URLSafeSerializer.
    - No cookie → generate UUID v4, sign, set cookie, return owner_id.
    - Valid cookie → return owner_id.
    - Invalid/tampered cookie → raise HTTPException(401).
    """
```

### Frontend — `api.service.ts` additions

```typescript
export interface DocumentItem {
  document_id: string;
  filename: string;
  size: number;
  uploaded_at: string;   // ISO 8601 UTC
}

export interface DeleteResponse {
  document_id: string;
  filename: string;
  chunks_removed: number;
}
```

New methods on `ApiService`:

```typescript
listDocuments(): Observable<DocumentItem[]>
deleteDocument(documentId: string): Observable<DeleteResponse>
```

### Frontend — `app.ts` additions

| Signal | Type | Purpose |
|---|---|---|
| `docs` | `signal<DocumentItem[]>` | Replaces the existing `{name, chunks}[]` signal; now backed by the API |
| `deleting` | `signal<Set<string>>` | Tracks in-flight document_ids to disable their delete buttons |
| `deleteError` | `signal<string \| null>` | Per-document error message |

New methods:

- `loadDocuments()` — calls `api.listDocuments()`, sets `docs`.
- `deleteDoc(documentId)` — guards against duplicate in-flight, calls `api.deleteDocument(documentId)`, removes from `docs` on 200, shows error on failure.

---

## Data Models

### ChromaDB chunk metadata (per chunk)

| Field | Type | Description |
|---|---|---|
| `source` | `string` | `document_id` (UUID v4) of the originating document |
| `owner_id` | `string` | UUID v4 from the session cookie (or `"admin"` for migrated docs) |
| `uploaded_at` | `string` | UTC ISO 8601 timestamp recorded at ingest time |
| `page` | `int \| null` | PDF page index (0-based), `null` for TXT/MD |

The `source` field currently holds the filename. After this change it holds the `document_id`. Queries for deletion and TTL use a ChromaDB `where` filter on both `source` and `owner_id` to avoid cross-user collisions.

### Filesystem layout

```
uploads/
  <owner_id>/                   # one dir per session
    <document_id>.pdf           # original filename extension preserved
    <document_id>.txt
  admin/                        # legacy migrated files
    <document_id>.pdf
```

The `document_id` is a UUID v4. The original filename is kept only in ChromaDB metadata (`filename` field added to chunk metadata) and in the `GET /documents` response (derived from scanning the directory and cross-referencing the Chroma `filename` metadata field).

> **Design decision:** Store the human-readable filename in Chroma metadata rather than re-encoding it into the filesystem path. This avoids filesystem character-escaping problems and keeps `document_id` as the sole filesystem identifier.

### API response shapes

#### `GET /documents`

```json
[
  {
    "document_id": "550e8400-e29b-41d4-a716-446655440000",
    "filename": "report.pdf",
    "size": 204800,
    "uploaded_at": "2024-01-15T10:30:00Z"
  }
]
```

#### `POST /documents` (updated)

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "file": "report.pdf",
  "chunks": 42,
  "suggestions": ["What is the main finding?", "..."]
}
```

#### `DELETE /documents/{document_id}` — 200

```json
{
  "document_id": "550e8400-e29b-41d4-a716-446655440000",
  "filename": "report.pdf",
  "chunks_removed": 42
}
```

#### `DELETE /documents/{document_id}` — error responses

| HTTP status | Condition |
|---|---|
| 400 | Malformed UUID, disallowed extension, or path traversal detected |
| 401 | Missing or tampered session cookie |
| 404 | `document_id` not found under `uploads/<owner_id>/` (also used when found under another owner to avoid enumeration) |
| 500 | Vectorstore or filesystem failure |

#### `GET /documents` — error responses

| HTTP status | Condition |
|---|---|
| 401 | Missing or tampered session cookie |

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Delete removes all chunks for the owner

*For any* valid `document_id` and `owner_id`, after `delete_document` completes successfully, querying the Vectorstore for chunks where `source = document_id` AND `owner_id = owner_id` SHALL return an empty result set.

**Validates: Requirements 3.1, 3.2**

### Property 2: Cross-owner chunks are untouched by deletion

*For any* two distinct `owner_id` values A and B, and any `document_id` that exists under owner A, calling `delete_document(document_id, owner_id=A)` SHALL leave the chunk count for owner B unchanged.

**Validates: Requirements 6.3, 6.5**

### Property 3: Document list excludes other owners' documents

*For any* `owner_id`, the list returned by `GET /documents` SHALL contain only documents whose on-disk path is under `uploads/<owner_id>/` — no document belonging to any other owner SHALL appear.

**Validates: Requirements 1.1, 6.2**

### Property 4: UUID validation rejects non-UUID identifiers

*For any* string that is not a well-formed RFC 4122 UUID v4, `DELETE /documents/{document_id}` SHALL return HTTP 400 and SHALL NOT perform any filesystem or Vectorstore operation.

**Validates: Requirements 5.3**

### Property 5: Path-traversal sequences always yield HTTP 400

*For any* `document_id` whose resolved filesystem path is not a strict child of `uploads/<owner_id>/`, the Delete API SHALL return HTTP 400 and SHALL NOT access, read, or delete any file.

**Validates: Requirements 2.5, 5.1, 5.2**

### Property 6: Session cookie round-trip preserves owner identity

*For any* `owner_id` (UUID v4), signing it into a session cookie with `URLSafeSerializer` and then verifying that cookie SHALL return the original `owner_id` unchanged.

**Validates: Requirements 7.1, 7.2**

### Property 7: RAG answers never include chunks from other owners

*For any* `owner_id`, the set of chunks retrieved by `similarity_search` SHALL be a subset of chunks whose `owner_id` metadata field equals the querying user's `owner_id`.

**Validates: Requirements 6.4**

### Property 8: Ingest chunk metadata completeness

*For any* valid file uploaded with a given `document_id` and `owner_id`, every chunk produced by `ingest_file` SHALL have `source = document_id`, `owner_id = owner_id`, and a non-empty `uploaded_at` ISO timestamp.

**Validates: Requirements 6.1, 9.1**

---

## Error Handling

| Scenario | Module | Behaviour |
|---|---|---|
| Vectorstore delete fails | `deletion.py` | Raise `VectorstoreDeletionError`; route returns HTTP 500; file untouched |
| File delete fails after chunk delete succeeds | `deletion.py` | Raise `FilesystemDeletionError`; route returns HTTP 500; logs `document_id` + filename at ERROR; MAY re-ingest to restore consistency |
| `document_id` not found on disk | `main.py` | HTTP 404 |
| `document_id` belongs to different owner | `main.py` | HTTP 404 (same as not-found; no ownership leak) |
| Malformed UUID | `main.py` | HTTP 400 with message `"document_id must be a valid UUID v4"` |
| Path traversal detected | `main.py` | HTTP 400; warning logged with offending `document_id` |
| Tampered/invalid session cookie | session dependency | HTTP 401 |
| Missing `SESSION_SECRET` at startup | `config.py` | `ValidationError` raised; server refuses to start |
| TTL task failure for one document | `main.py` lifespan | Log at ERROR; continue with remaining documents |
| Legacy migration failure for one file | `migration.py` | Log at ERROR; continue with remaining files |
| Scanned PDF (no extractable text) | `ingest.py` | HTTP 422 (unchanged) |
| File exceeds 10 MB | `main.py` | HTTP 413 (unchanged) |
| Unsupported file extension | `main.py` | HTTP 400 (unchanged) |

### Atomicity guarantee

The two-phase delete (chunks first, then file) provides a consistent ordering: if the process crashes between the two steps, re-uploading the same document will generate a new `document_id` and the orphaned file will either be cleaned up by the TTL task (after 24 h) or be re-deletable by the user if they reload the document list. The design accepts this small window of inconsistency in exchange for not requiring a distributed transaction.

---

## Testing Strategy

### Unit tests (example-based)

Located in `backend/tests/test_api.py` and new `backend/tests/test_deletion.py`:

- `GET /documents` returns empty list for new session.
- `GET /documents` returns correct metadata after upload.
- `DELETE /documents/{id}` with unknown `document_id` returns 404.
- `DELETE /documents/{id}` with another owner's `document_id` returns 404.
- `DELETE /documents/{id}` with malformed UUID returns 400.
- `DELETE /documents/{id}` with path-traversal string returns 400.
- `DELETE /documents/{id}` when Vectorstore call raises returns 500 and file is untouched.
- `DELETE /documents/{id}` when file unlink raises after Chroma succeeds returns 500 and logs at ERROR.
- Session cookie: missing cookie generates new `owner_id` and sets `Set-Cookie`.
- Session cookie: tampered cookie returns 401.
- `delete_document` with zero matching chunks proceeds and reports `chunks_removed=0`.
- Legacy migration moves flat files to `uploads/admin/` and updates Chroma metadata.

### Property-based tests

Using **Hypothesis** (Python), configured for a minimum of **100 examples** per property test.

Each test is tagged with a comment in the format:
`# Feature: document-deletion, Property N: <property text>`

| Property | Test description | Hypothesis strategy |
|---|---|---|
| P1: Delete removes all chunks | Generate random `document_id`/`owner_id`, ingest mock chunks, delete, assert zero matching chunks remain | `st.uuids()`, mock Chroma |
| P2: Cross-owner chunks untouched | Generate two distinct owners, ingest chunks for both, delete one owner's doc, assert other owner's chunks unchanged | `st.uuids()` × 2, mock Chroma |
| P3: List excludes other owners | Generate N owners each with M documents, list for one owner, assert all returned docs belong to that owner | `st.lists(st.uuids())`, temp dirs |
| P4: UUID validation rejects non-UUIDs | Generate arbitrary strings that are NOT valid UUIDs, assert HTTP 400, assert no FS/Chroma calls made | `st.text()` filtered, mock FS |
| P5: Path traversal always HTTP 400 | Generate `document_id` strings containing `../` or `..\`, assert HTTP 400, assert no file access | `st.from_regex(r'.*\.\./.*')` |
| P6: Cookie round-trip | Generate arbitrary UUID v4 strings, sign + verify, assert identity | `st.uuids()` |
| P7: RAG answers never include other-owner chunks | Generate random queries and mixed-owner chunk sets, run retrieval, assert all returned chunks match querying owner | `st.text()`, mock Chroma with owner metadata |
| P8: Ingest chunk metadata completeness | Generate valid file content + random `document_id`/`owner_id`, call `ingest_file`, assert every chunk has correct metadata | `st.uuids()`, `st.text()`, mock Chroma |

**Property test configuration:**

```python
from hypothesis import given, settings
settings.register_profile("ci", max_examples=100)
settings.load_profile("ci")
```

Each property test uses mocked Chroma and filesystem fixtures from `conftest.py` — no real OpenAI or ChromaDB calls.
