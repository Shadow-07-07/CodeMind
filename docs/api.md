# CodeMind HTTP API

Local API requests use `http://127.0.0.1:8000`. In Compose, use the frontend origin. Send `Authorization: Bearer <owner-token-member-session-or-personal-token>` on protected requests when authentication is enabled. Personal Gemini keys are submitted over HTTPS through account settings and never returned by the API.

| Method and route | Access | Purpose |
| --- | --- | --- |
| GET /health | Public | Liveness, service name, configuration and authentication flags |
| GET /ready | Public | Checks storage. Outside self-service mode also checks the server key and embedding configuration |
| GET /workspace | Protected | Current revision, totals, engine, model and upload limit |
| POST /upload | Protected | Index one multipart file |
| POST /upload/reset | Protected | Clear all active documents |
| POST /query | Protected | Retrieve excerpts and generate an answer |

Health checks make no billable provider calls. They cannot validate key permissions, model availability or provider quotas.

## Self-service access

With `ACCESS_MODE=self_service`, uncredentialed `GET /workspace` returns 401 with `X-Access-Mode: self_service` and optionally `X-Google-Client-ID`. Send JSON for all calls below.

| POST route | Credentials and result |
| --- | --- |
| /auth/register | Public. Send `username`, `password` (15–128 characters), `workspace_name` (1–64 characters). Returns a 12-hour account session in `token`, `expires_in` in seconds and a one-time display value in `workspace_token`. |
| /auth/google | Public when configured. Send the Google ID token in `credential` and the random `nonce` used by Google Identity Services. First use creates the account. Subsequent sign-ins return only a session and lifetime. |
| /auth/personal/name | Account session required. Send `workspace_name` to rename the private workspace. |
| /auth/personal/key | Account session required. Send `key` with a Gemini API key or JSON null to remove it. Returns `configured`. |
| /auth/personal/token | Account session required. Returns a new `workspace_token` and invalidates its predecessor. |

Use the personal token as a bearer credential for workspace, upload, reset and query. It survives logout. The summary includes `personal`, `workspace_name` and `can_manage` for self-service accounts. A missing Gemini key blocks upload and query with HTTP 403. Tokens do not grant access to management routes.

## Invitations and account sessions

Invitation routes also work in self-service mode. When `ACCESS_MODE=invites`, a 401 on `GET /workspace` includes `X-Access-Mode: invites`. Successful summaries include `username` and the boolean `owner`. The API selects the index using only the authenticated identity. Send JSON for authentication POSTs.

| Route | Access and behavior |
| --- | --- |
| POST /auth/invite | Owner sends `username` (3–32 ASCII letters, digits, underscores or hyphens starting with a letter or digit). Returns lowercase username, one-time code and expiry in Unix seconds. |
| GET /auth/members | Owner receives member IDs, usernames and pending invitation expirations. Active accounts have a null expiry. |
| POST /auth/revoke | Owner sends `id` to cancel a pending invite or revoke the account and its sessions. |
| POST /auth/accept | Recipient supplies `username`, `code` and `password` (15–128 characters) within 24 hours. Returns `token` and `expires_in` in seconds. |
| POST /auth/login | Member supplies `username` and `password`. Returns a new 12-hour session token and `expires_in`. |
| POST /auth/logout | Invalidates the current member session. The owner token is rotated via server configuration. |

## Workspace

```json
{
  "documents": 12,
  "chunks": 48,
  "revision": "5ff45658d4db4f09bb676dffda482125",
  "engine": "FAISS",
  "compatible": true,
  "chat_model": "gemini-3.8-flash",
  "max_upload_size_mb": 50,
  "configured": true
}
```

Pass the returned revision in the optional `X-Workspace-Revision` header on each POST. Send `empty` for a null revision. The UI always sends this header. A stale revision yields 409. Refresh before resubmitting, especially for destructive operations. Omitting the header targets whatever workspace is current.

## Upload and reset

Send multipart form field `file` to `POST /upload?reset=false`. Set `reset=true` to replace the collection after embedding succeeds. Example for a POSIX shell with the token in an environment variable.

```sh
curl -fsS -H "Authorization: Bearer $WORKSPACE_TOKEN" \
  -F file=@README.md http://127.0.0.1:5173/upload
```

The response includes `filename`, `message`, `reset`, counts `documents` and `chunks` for this upload, plus `workspace` with current totals. Adding the same file again appends another copy. After an ambiguous timeout, inspect the revision before retrying.

`POST /upload/reset` takes no body. It returns `message` and a boolean `cleared` indicating whether records were removed.

## Query

Send JSON to `POST /query`.

```json
{
  "question": "Which middleware runs first?",
  "k": 5,
  "history": [
    {"role": "user", "content": "Where is the API defined?"},
    {"role": "assistant", "content": "In backend/app/main.py."}
  ]
}
```

The trimmed question must have 2–4,000 characters. Optional `k` is an integer from 1 to 10. Optional history has at most six entries, each with role `user` or `assistant` and 1–8,000 characters of content. Unknown fields are rejected.

```json
{
  "answer": "The CORS middleware wraps the workspace guard [1].",
  "sources": [
    {"source": "backend/app/main.py", "file_type": ".py", "content": "app.add_middleware(...)"}
  ]
}
```

Sources follow retrieval order. A citation like [1] refers to the first entry. The model may omit or misstate citations.

## Errors

The API returns a string `detail` and a server-generated `X-Request-ID`. Upstream proxies can also return their own errors. Supply the request ID when reporting a failure.

| Status | Meaning |
| --- | --- |
| 400 | Unreadable or unsupported file, unsafe archive or missing index |
| 401 / 403 | Missing or invalid token, or blocked development origin |
| 409 | Stale revision or incompatible embedding settings |
| 413 | Request, file, expansion, page or chunk limit exceeded |
| 422 | Invalid fields or missing file |
| 429 | Local capacity or provider quota reached |
| 500 | Unexpected internal error |
| 502 / 503 / 504 | Provider rejection or invalid response, unavailable storage or configuration, or timeout |
