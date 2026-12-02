# Requirements Document

## Introduction

This feature adds document deletion to the Docs Assistant application. Currently users can upload PDF, TXT, and Markdown files, but there is no way to remove them. When a document is deleted, the backend must remove the file from the `uploads/<owner_id>/` directory and purge every ChromaDB chunk whose `source` metadata matches that document. After deletion, the document no longer appears in the document list and its content is excluded from future RAG answers.

`owner_id` is derived from a server-signed anonymous session cookie — no login is required. On a user's first request the backend issues a new UUID v4 `owner_id`, signs it into a session cookie, and uses that identity for all subsequent requests from the same browser. A tampered or structurally invalid cookie signature returns HTTP 401.

## Dependencies

- **Session cookie authentication**: The backend provides `owner_id` via a server-signed anonymous session cookie (HttpOnly, Secure, SameSite=Lax). No user login is required. On a user's first request the backend generates a UUID v4 as `owner_id`, signs it, and sets the cookie in the response. On subsequent requests the backend validates the cookie signature; if the signature is invalid or the cookie has been tampered with, the backend returns HTTP 401. If no cookie is present at all, the backend issues a new session (see Requirement 7). This mechanism is fully in scope for this spec.

## Glossary

- **Document**: A file previously uploaded by the user and stored at `uploads/<owner_id>/<document_id>.<ext>`. The subdirectory structure ensures that files from different users sharing the same filename never collide.
- **document_id**: A universally unique identifier (UUID v4, RFC 4122) generated at upload time and permanently associated with a Document. Because the filesystem path includes `document_id`, two uploads of identically named files always occupy distinct paths.
- **owner_id**: A UUID v4 derived from the authenticated user's session cookie. It is stored as metadata on the Document record and on each Chunk and is used as the subdirectory name under `uploads/`.
- **Chunk**: A text segment derived from a Document and stored as a vector embedding in ChromaDB with a `source` metadata field equal to the originating `document_id` and an `owner_id` metadata field equal to the uploader's `owner_id`.
- **ChromaDB**: The embedded vector database that persists chunks at `backend/chroma_data/`.
- **Backend**: The FastAPI application defined in `backend/app/main.py`.
- **API**: The HTTP interface exposed by the Backend.
- **Document_List_API**: The API endpoint that returns the list of documents owned by the authenticated user.
- **Delete_API**: The API endpoint that accepts a deletion request for a document identified by `document_id`.
- **Frontend**: The Angular 21 single-page application that calls the Backend through `ApiService`.
- **ApiService**: The Angular service in `frontend/src/app/core/api.service.ts` — the only place that calls `HttpClient`.
- **Vectorstore**: The ChromaDB collection named `docs`, managed via `get_vectorstore()` in `ingest.py`.
- **Session Cookie**: An HttpOnly, Secure, SameSite=Lax cookie set by the Backend that contains a server-signed `owner_id` (UUID v4). The signature prevents tampering; possession of the cookie proves session identity without requiring a user account.
- **TTL**: The time-to-live period of 24 hours applied to every uploaded Document, measured from the `uploaded_at` timestamp recorded at ingest time.

## Requirements

### Requirement 1: List Uploaded Documents

**User Story:** As a user, I want to see the list of documents I have uploaded, so that I know which files are available for deletion.

#### Acceptance Criteria

1. THE Document_List_API SHALL expose a `GET /documents` endpoint that returns the `document_id`, filename, and size (in bytes) for each Document whose `owner_id` matches the authenticated user's identity.
2. WHEN the authenticated user has no uploaded documents, THE Document_List_API SHALL return an empty list.
3. THE Document_List_API SHALL return only Documents with file extensions `.pdf`, `.txt`, or `.md` (case-insensitive).
4. THE Document_List_API SHALL return the response in under 500 ms for a directory containing up to 100 files.
5. WHEN a request is received without a valid `owner_id` (missing session cookie or invalid cookie signature), THE Document_List_API SHALL return HTTP 401 before performing any other operation.

---

### Requirement 2: Delete a Document via API

**User Story:** As a user, I want to delete an uploaded document through the API, so that the file and its associated content are permanently removed from the system.

#### Acceptance Criteria

1. THE Delete_API SHALL expose a `DELETE /documents/{document_id}` endpoint that accepts a URL-encoded `document_id`.
2. WHEN a valid `document_id` is supplied, the corresponding Document exists, and the Document's `owner_id` matches the authenticated user's identity, THE Delete_API SHALL delete the file from the filesystem and return HTTP 200 with a confirmation payload containing the deleted `document_id`, filename, and the count of ChromaDB chunks removed.
3. WHEN the requested `document_id` does not exist in `uploads/<owner_id>/`, THE Delete_API SHALL return HTTP 404 with a descriptive error message.
4. WHEN the requested `document_id` exists but its `owner_id` does not match the authenticated user's identity, THE Delete_API SHALL return HTTP 404 and SHALL NOT reveal that the document exists.
5. WHEN the filename associated with the `document_id` contains path-traversal sequences (e.g., `../`, `..\\`), THE Delete_API SHALL return HTTP 400 and SHALL NOT access any path outside the `uploads/<owner_id>/` directory.
6. WHEN the filename associated with the `document_id` has an extension that is not `.pdf`, `.txt`, or `.md` (case-insensitive), THE Delete_API SHALL return HTTP 400 with a descriptive error message.
7. WHEN a request is received without a valid `owner_id` (missing session cookie or invalid cookie signature), THE Delete_API SHALL return HTTP 401 before performing any other operation.

---

### Requirement 3: Remove Chunks from ChromaDB

**User Story:** As a user, I want all vector chunks belonging to a deleted document to be removed from the knowledge base, so that the deleted document's content no longer appears in future answers.

#### Acceptance Criteria

1. WHEN a deletion request is validated, THE Backend SHALL first query the Vectorstore for all Chunks whose `source` metadata field equals the `document_id` and whose `owner_id` metadata field equals the authenticated user's identity, and SHALL delete those Chunks from the Vectorstore before removing the file from the filesystem.
2. WHEN no Chunks with a matching `source` and `owner_id` exist in the Vectorstore, THE Backend SHALL proceed to filesystem deletion without error and SHALL report zero chunks removed.
3. WHEN chunk deletion from the Vectorstore fails, THE Backend SHALL return HTTP 500 and SHALL NOT delete the file from the filesystem, leaving the Document intact.
4. WHEN Vectorstore chunk deletion succeeds but the subsequent filesystem deletion fails, THE Backend SHALL log the inconsistency (including the `document_id` and filename) and SHALL return HTTP 500; THE Backend MAY attempt a best-effort re-ingest of the file to restore Vectorstore consistency.
5. THE Backend SHALL remove Chunks in a single Vectorstore operation rather than one-by-one to minimise latency.

---

### Requirement 4: Frontend Delete Action

**User Story:** As a user, I want to delete a document from the UI, so that I can manage my uploaded files without using the API directly.

#### Acceptance Criteria

1. THE Frontend SHALL display the list of uploaded documents fetched from `GET /documents` after a file is successfully uploaded; the `document_id` returned by the API SHALL be used as the identifier for subsequent delete actions.
2. WHEN the user triggers a delete action for a document, THE Frontend SHALL call `DELETE /documents/{document_id}` via ApiService, supplying the `document_id` obtained from the document list, and SHALL NOT call `HttpClient` directly.
3. WHEN the Delete_API returns HTTP 200, THE Frontend SHALL remove the deleted document from the displayed list without requiring a full page reload.
4. WHEN the Delete_API returns an error, THE Frontend SHALL display a user-visible error message describing the failure.
5. WHILE a deletion request is in-flight, THE Frontend SHALL disable the delete action for that document to prevent duplicate requests.

---

### Requirement 5: Input Validation and Security

**User Story:** As a system operator, I want all deletion inputs to be validated and sandboxed, so that the API cannot be used to delete files outside the uploads directory.

#### Acceptance Criteria

1. THE Delete_API SHALL resolve the target path using the canonical filesystem path and SHALL verify the resolved path is a child of the canonical `uploads/<owner_id>/` directory for the authenticated user before performing any filesystem operation.
2. IF the resolved path is not a child of the `uploads/<owner_id>/` directory, THEN THE Delete_API SHALL return HTTP 400 and SHALL log a warning containing the offending `document_id`.
3. THE Delete_API SHALL validate that the `document_id` path parameter is a well-formed UUID (RFC 4122); IF the value is not a valid UUID, THE Delete_API SHALL return HTTP 400 with a descriptive error message.

---

### Requirement 6: Ownership Scoping

**User Story:** As a user, I want my documents to be isolated from other users' documents, so that I can only list, query, and delete files I uploaded myself.

#### Acceptance Criteria

1. WHEN a Document is ingested, THE Backend SHALL generate a UUID v4 as `document_id`, store the file at `uploads/<owner_id>/<document_id>.<ext>`, and store the `owner_id` and `document_id` as metadata on every Chunk derived from that Document.
2. THE Document_List_API SHALL return only Documents whose `owner_id` matches the authenticated user's identity; Documents belonging to other users SHALL NOT appear in the response.
3. THE Delete_API SHALL scope all filesystem and Vectorstore operations to Documents whose `owner_id` matches the authenticated user's identity.
4. WHEN the RAG pipeline retrieves Chunks to answer a question, THE Backend SHALL filter retrieved Chunks to those whose `owner_id` matches the authenticated user's identity, so that answers are grounded only in that user's documents.
5. IF an authenticated user attempts to delete a Document whose `owner_id` does not match their identity, THEN THE Delete_API SHALL return HTTP 404 and SHALL NOT perform any filesystem or Vectorstore operation.
6. WHEN a request is received without a valid `owner_id` (missing session cookie or invalid cookie signature), THE Backend SHALL return HTTP 401 before performing any other operation.

---

### Requirement 7: Session Cookie Issuance

**User Story:** As a user, I want the application to recognise me across requests without requiring login, so that my documents are associated with my browser session automatically.

#### Acceptance Criteria

1. WHEN a request arrives without any session cookie, THE Backend SHALL generate a UUID v4 as `owner_id`, sign a session cookie (HttpOnly, Secure, SameSite=Lax), set it in the response, and proceed with the request using the new identity; this SHALL NOT return HTTP 401.
2. WHEN a request arrives with a session cookie whose signature is invalid or has been tampered with, THE Backend SHALL return HTTP 401 and SHALL NOT issue a new session cookie in that response.
3. THE Backend SHALL sign session cookies using a secret key configured via an environment variable; THE Backend SHALL fail fast at startup if the secret key is absent or empty.
4. THE Backend SHALL NOT require any login, password, or account creation to issue a session cookie.

---

### Requirement 8: Legacy Document Migration

**User Story:** As a system operator, I want documents uploaded before the `owner_id` field was introduced to remain accessible, so that existing functionality continues to work after the upgrade.

#### Acceptance Criteria

1. WHEN the Backend starts, THE Backend SHALL scan the `uploads/` directory and the Vectorstore for Documents and Chunks that have no `owner_id` metadata and SHALL assign them `owner_id = "admin"`.
2. WHEN legacy Documents are detected at startup, THE Backend SHALL move their files from the flat `uploads/` path to `uploads/admin/<document_id>.<ext>` and update the `owner_id` metadata on all associated Chunks to `"admin"`.
3. WHEN no legacy Documents are detected at startup, THE Backend SHALL skip the migration step without error.
4. AFTER migration completes, all existing Documents SHALL be accessible and deletable by requests authenticated with `owner_id = "admin"`.
5. THE Backend SHALL log the count of Documents and Chunks migrated at the INFO level; IF any individual Document migration fails, THE Backend SHALL log the failure at the ERROR level and continue migrating the remaining Documents.

---

### Requirement 9: Document Time-to-Live (TTL)

**User Story:** As a system operator, I want uploaded documents to expire automatically after 24 hours, so that the storage does not accumulate stale files indefinitely.

#### Acceptance Criteria

1. WHEN a Document is ingested, THE Backend SHALL record the current UTC timestamp as `uploaded_at` metadata on the Document record and on every Chunk derived from that Document.
2. THE Backend SHALL run a background task (using APScheduler or a FastAPI lifespan task) that periodically scans all Documents and identifies those whose `uploaded_at` timestamp is more than 24 hours in the past.
3. WHEN the background task identifies an expired Document, THE Backend SHALL delete the Document's Chunks from the Vectorstore before deleting the file from the filesystem, following the same atomic deletion order defined in Requirement 3.
4. THE Backend SHALL scope TTL cleanup to each Document's `owner_id` so that the deletion operations mirror the per-user isolation enforced by the Delete_API.
5. WHEN TTL cleanup fails for an individual Document, THE Backend SHALL log the failure (including `document_id` and `owner_id`) at the ERROR level and SHALL continue processing remaining expired Documents.
6. THE Background task SHALL complete each cleanup cycle within a reasonable time and SHALL NOT block request handling.
