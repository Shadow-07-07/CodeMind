# CodeMind architecture

## Request path

Vite proxies development requests to FastAPI. In Compose, an unprivileged Nginx process serves the compiled SPA and proxies API routes on the same origin. A standalone FastAPI process also serves an adjacent `frontend/dist` when present at startup.

CORS wraps the workspace guard so frontend clients can read error responses. The guard checks access before parsing uploads, limits both declared and received body sizes, bounds concurrent POSTs and assigns request IDs. FastAPI runs synchronous endpoints in its worker thread pool. The server keeps no conversation transcript.

## Ingestion and storage

1. Read a bounded file from the multipart spool. Reject unsafe paths and excessive ZIP expansion. Extract PDF text with page markers. Skip blank or binary text files.
2. Split text with recursive separators for common code boundaries. This is a text splitter and does not build a syntax tree.
3. Send batches of at most 25 chunks to Gemini. Validate vector count, shape, magnitude and finite values, then normalize to float32. Failures leave the existing workspace intact.
4. Start a SQLite write transaction and compare the revision observed before embedding. A competing update causes a conflict. Replacement deletes previous rows and inserts the new rows and metadata inside one transaction.
5. Invalidate the process cache. The next query builds an inner-product FAISS index or a NumPy matrix using normalized vectors. The persisted store contains text and numeric bytes. No Python objects are loaded from disk.

## Retrieval and generation

A query checks the stored embedding model and revision, embeds the question, ranks chunks by cosine similarity and sends numbered excerpts, recent history and the question as JSON alongside separate system instructions. The response includes the retrieved excerpts for inspection. History informs generation. Retrieval itself uses the current question.

An in-flight query uses a snapshot. An index change cannot retract content already sent to Gemini or another client. The UI discards old conversation state when it observes a new revision.

## Operating boundaries

Self-service accounts have a private workspace record linked to the existing member ID. First login with Google creates an independent account keyed by the verified Google subject. The API verifies the signature, audience, issuer, expiration and nonce and records consumed nonces until expiration. See [Google ID token verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token).

Personal workspace tokens are stored as digests. A token can access project data but only an account session can change settings. The provider client resolves the active account at call time, including on cached searches. A missing or unreadable personal key fails the request. Keys use [AES-GCM](https://cryptography.io/en/latest/hazmat/primitives/aead/) with a fresh random nonce and the member ID as associated data. Keys are decrypted server-side to call Google.

In both account modes the owner token authorizes the original index and membership administration. The guard verifies opaque bearer sessions and binds the account identity to the request before dispatch. FastAPI propagates the request context into worker threads. Each member's server-generated ID selects a distinct SQLite database. The search cache key includes both the database path and revision. In legacy shared mode all token holders use the same original index.

Passwords use scrypt with an individual random salt. Invitation and session values are random 32-byte secrets stored as SHA-256 digests. Invitation consumption and session creation share one transaction. The browser removes the link fragment and retains credentials only in memory. [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) and [session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) cover the design choices.

SQLite and a process-local search cache target a single host. Rate and concurrency limits are per worker. Use one API worker, persistent local storage and an upstream gateway for broader traffic controls. PDF parsing runs in process and large or hostile documents can consume significant resources. For untrusted public ingestion, isolate parsing in resource-limited workers and enforce per-account quotas before exposing the service.
