# Deploying CodeMind

## Deployment target

Use one API worker and persistent local storage. The included stack binds to loopback. Terminate HTTPS at your gateway before allowing remote access. Keep the API private. Disk space, process limits and upload parsing are shared across accounts.

## Self-service access

1. In the backend environment set `ACCESS_MODE=self_service`. Use a random owner-only `WORKSPACE_TOKEN` and generate `KEY_ENCRYPTION_SECRET` once with `python -c "import secrets; print(secrets.token_hex(32))"`. Back up the encryption secret separately from the data volume. Replacing or losing it makes saved keys unreadable until users re-enter them. Use a fresh owner token when migrating from shared access.
2. Keep the persistent volume and run `docker compose up -d --build --wait`. The original index and invited accounts retain their previous access. The owner and invited members still use the optional server key. Personal workspaces require the member's own Gemini key for embedding and generation. Quotas depend on the Google project behind that key. CodeMind does not meter separate spending limits.
3. Select **Create workspace** and enter a workspace name, username and password. Alternatively, Google sign-in creates a workspace on first use. Each account has one private index. Save the generated token in a password manager. It grants read, upload, replace and clear permissions. It stays valid until regeneration or account revocation. Keep it out of URLs.
4. In **Workspace settings**, save your [Gemini key](https://aistudio.google.com/apikey). The server checks the format and encrypts the value. The first upload checks provider access. The host can decrypt the key, so use a trusted deployment. Sign in with your account to rename the workspace, replace or remove the key, or regenerate the token. A lost password cannot be reset in this version.
5. Use **Use a workspace or owner token** to enter the owner account. **Manage access** lists personal accounts and invitations. Revoking a personal account invalidates sessions, removes the encrypted key and retires its token. A user can register a fresh account while public signup is enabled. To pause personal access, switch back to `invites` and restart. This retains personal data on disk.

Before public exposure, rate limit registrations and authentication per client at your HTTPS gateway, limit disk use, monitor capacity and isolate untrusted file parsing. The built-in account cap and per-process limits do not prevent a single client exhausting shared resources. Operators with server access can read stored data.

### Google sign-in

Create a **Web application** client following [Google's setup guide](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid). Register the deployed HTTPS origin, including any nonstandard port. For local tests register both `http://localhost` and `http://localhost:5173` and open the latter. Set `GOOGLE_CLIENT_ID` on the backend and recreate it. No OAuth client secret is used. A blank client ID hides the Google button. Google and password accounts remain separate. Use the same sign-in method on return. If you supply your own CSP, allow Google Identity Services as described in Google's guide.

## Invite-only access

1. Set `ACCESS_MODE=invites` in the **deployed** backend environment. Set a fresh random `WORKSPACE_TOKEN` known only to the owner, especially when migrating from a shared workspace. Keep `GOOGLE_API_KEY` server-side. Existing installations that omit `ACCESS_MODE` retain shared access. The example file opts into self-service registration.
2. Start or recreate the containers with `docker compose up -d --build --wait`. The original index stays with the owner. Existing shared-token users need invitations and begin with empty indexes. Retire the previous token before sharing the site.
3. Open the public HTTPS site, choose **Owner access**, unlock and select **Manage access**. Enter a unique username and choose **Create invite**. Copy the link before closing the dialog. It uses the current origin, so a localhost link only works on your own computer.
4. Send the link privately to the intended recipient. Whoever claims it first can set the password. It expires in 24 hours and can be used once. No email service is required. The recipient sets a password of 15–128 characters and signs in with their assigned username on future visits.
5. Cancel an unused link or revoke a member in **Manage access**. Revocation blocks new requests from all their sessions. Previously displayed content and requests already in progress may remain. Reusing a username creates a fresh workspace. Revocation removes account credentials but leaves the old index file on disk. Record the member ID from `GET /auth/members` before revocation if needed for retention. There is no self-service password recovery. Keep the original files.

Sessions expire after 12 hours. **Lock** signs a member out. Reloading forgets the browser credential. Five consecutive incorrect passwords pause sign-in for one minute. Limit authentication attempts at the gateway as well. Configure provider budgets and monitor usage because individual spending caps are not enforced. Workspace separation applies to the application. Operators with storage access can read the databases.

## Compose setup

1. Create `backend/.env` from [the example](../backend/.env.example) or update the existing file. Choose the access mode above and set the required secrets. Generate a token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Store it in a secret manager. Never put either secret in frontend environment variables.
2. Run `docker compose config --quiet` to validate syntax without printing resolved values, then `docker compose up --build --wait`. The backend runs as UID 10001. Mount a writable local volume at `/app/storage`. Compose provisions a new named volume by default.
3. Visit [readiness](http://127.0.0.1:5173/ready) and [the UI](http://127.0.0.1:5173). An uncredentialed request to `/workspace` should return 401. Unlock, upload a harmless sample and check a citation. This final check uses the selected workspace’s Gemini quota.
4. For remote access, proxy the entire origin to `127.0.0.1:5173`. Configure TLS, per-client rate limits, authentication attempt limits, a body cap matching your configured upload limit plus multipart overhead, and an upstream timeout of at least 125 seconds. Keep request bodies, authorization headers and query strings out of gateway logs.

Use `docker compose down` to stop the stack while retaining data. Avoid the volume deletion flag when stopping a real workspace. Restart after changing configuration. To rotate the owner token, replace WORKSPACE_TOKEN and recreate the backend. Preserve KEY_ENCRYPTION_SECRET. Previously loaded browser content remains visible until users lock or close those tabs.

## Other hosting arrangements

### CodeMind on Vercel and Render

The production Vite project uses `VITE_API_URL=https://codemind-backend-c581.onrender.com`. On that specific Render hostname the API defaults to production, self-service signup and the allowed browser origin `https://code-mind-eosin.vercel.app`. An explicit `CORS_ORIGINS` replaces this default. Include the exact HTTPS frontend origin in that list. Set `ACCESS_MODE=self_service` to enable personal accounts when overriding the default. Other hosts still require explicit configuration.

Set a private `WORKSPACE_TOKEN` in Render to enable owner login. The hosted self-service fallback disables owner access when this is missing. Set a separate `KEY_ENCRYPTION_SECRET` before onboarding users. If absent, this service generates a private `.personal-key` in the SQLite directory. Preserve its value when moving it to a managed secret or existing keys will need to be re-entered. Keep this file out of database exports.

Set `VECTOR_STORE_PATH` to a [persistent disk](https://render.com/docs/disks) mount to retain accounts, indexes and any generated key across restarts and deploys. Render's default filesystem is ephemeral. Keep secrets out of Vercel's browser variables.

Verify a request to `/workspace` with the frontend Origin returns 401, the matching `Access-Control-Allow-Origin` and `X-Access-Mode: self_service`. The browser should then display sign-in. A sleeping API may take a minute to respond.

### Standalone process

For a single process, run `npm ci && npm run build` inside `frontend`. Keep the built directory adjacent to `backend`. Set `APP_ENV=production`, install the backend requirements and start `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log` from `backend` behind a local gateway.

For a separate static host, set `VITE_API_URL` to the trusted HTTPS API origin **before building**. This value controls where the browser sends both the workspace token and files. Set `CORS_ORIGINS` on the API to the exact frontend origin. Allow the API in your static host's CSP connect policy. The included Compose Nginx policy assumes same-origin traffic.

## Settings

| Setting | Default or requirement |
| --- | --- |
| APP_ENV | development for local runs, production in Docker |
| KEY_ENCRYPTION_SECRET | Required in self_service mode, 64 lowercase hexadecimal characters |
| GOOGLE_CLIENT_ID | Optional Google web client ID for self-service sign-in |
| MAX_PERSONAL_ACCOUNTS | 500 by default, applies to self-service registration |
| ACCESS_MODE | `self_service` for personal Gemini keys, `invites` for private accounts or `shared` for the original single index. Defaults to `shared` when omitted |
| WORKSPACE_TOKEN | Required in production, at least 32 printable ASCII characters without spaces |
| GOOGLE_API_KEY | Server-side Gemini key, with GEMINI_API_KEY as a fallback |
| GEMINI_CHAT_MODEL | gemini-3.8-flash |
| GEMINI_EMBEDDING_MODEL | gemini-embedding-001, requires batch embedding and retrieval task types |
| VECTOR_STORE_PATH | backend/storage/faiss, relative overrides resolve from the process working directory |
| CORS_ORIGINS | Comma-separated localhost and 127.0.0.1 origins on port 5173. Wildcards rejected in production |
| MAX_UPLOAD_SIZE_MB | 50, range 1–100 |
| MAX_UPLOAD_CHUNKS / MAX_INDEX_CHUNKS | 1,000 per upload and 10,000 total |
| CHUNK_SIZE / CHUNK_OVERLAP | 1,200 and 200 characters |
| RETRIEVAL_K | 5, range 1–10 |

The API allows four concurrent POSTs and 60 POSTs per rolling minute per process across all workspaces. ZIPs are limited to 10,000 entries and 150 MiB expanded. PDFs are capped at 500 pages each. Upload text, chunk count and provider quotas can impose lower practical limits. Start with a small focused selection of files.

Check the provider's [model catalog](https://ai.google.dev/gemini-api/docs/models) and [embedding API](https://ai.google.dev/gemini-api/docs/embeddings) before switching models. Changing the embedding model requires replacing the whole index. The API does not silently switch providers or embedding models.

## Upgrading and recovery

- Under `VECTOR_STORE_PATH`, `workspace.sqlite3` holds the original index, `accounts.sqlite3` holds credentials and sessions, and `member-<id>.sqlite3` holds each private index. Back up the entire directory together. Restoring an old backup may restore revoked accounts, invitations or sessions. Compose uses the `codemind_workspace` volume. The previous `codemind_storage` volume and legacy `index.faiss`, `index.pkl` and `native_store.pkl` files are never imported or removed. Keep original files and a backup, then re-upload the source collection. Retire legacy copies separately under your retention policy.
- Encrypt the volume and backups. For an offline backup, stop the backend and take a consistent snapshot of the entire storage directory. Record the embedding model and application version with the backup. Test restoration on an isolated instance. Restore while stopped and verify volume ownership, readiness and a known query before routing traffic.
- An index reset removes active records. It does not purge backups, browser copies, old volume data or information already sent to Gemini.

## Operations

Use `/health` for process liveness and `/ready` for key presence, database reads and embedding compatibility of the original index. In self-service mode readiness checks storage and allows an absent server key. Members see compatibility for their own index after login. Neither calls Gemini. A missing token prevents production startup. A missing Gemini key leaves the workspace visible with a setup warning. A model mismatch requires replacing the index or restoring the matching configuration.

Monitor request IDs, response statuses, latency, disk space, memory and provider quotas. On 409 refresh the workspace, on 429 reduce request volume and on 5xx correlate the request ID with server logs. Inspect the workspace before retrying a timed-out write to avoid duplicate additions. See the [API reference](api.md) for response details.

When Gemini returns HTTP 503, CodeMind retries once on the same model if the delay fits the request budget. It honors numeric Retry-After values and does not automatically retry quota errors or ambiguous timeouts. If a model consistently times out, set `GEMINI_CHAT_MODEL` in `backend/.env` to an available lower-latency chat model and run `docker compose up -d --wait` to recreate the backend. Changing only the chat model leaves existing embeddings usable.
