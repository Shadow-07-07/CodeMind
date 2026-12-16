# CodeMind

CodeMind answers questions about a collection of code and technical documents. Upload a repository ZIP or an individual file, ask a question, then expand a numbered source to check the exact text that Gemini received.

The React interface talks to FastAPI. The API splits documents with LangChain, embeds text with Gemini, stores chunks and vectors in SQLite, and searches normalized vectors with FAISS or NumPy.

**Self-service workspaces** — With `ACCESS_MODE=self_service`, anyone can create a private workspace with a username and password or Google sign-in when configured. Each new account gets a personal workspace token and supplies its own Gemini key. **Workspace settings** manages the name, key and token. [Set up self-service access](docs/deployment.md#self-service-access).

**Invite-only workspaces** — Set `ACCESS_MODE=invites` to give each invited member a private index. The owner manages invitations and keeps the original workspace. Members share the server’s Gemini quota. The legacy `shared` mode gives all token holders full access to one index.

**Data handling** — Remove secrets and private material you cannot share with Google before upload. Gemini receives document text for embedding, then questions, retrieved excerpts and recent chat history for generation. Stored chunks contain readable source code. Review generated suggestions against the cited files.

## First run

Use Python 3.12 and Node.js 22, or Docker Compose. Make a copy of [backend/.env.example](backend/.env.example) named `backend/.env` if it does not already exist. Keep `ACCESS_MODE=self_service`. Generate two distinct secrets and assign the first to `WORKSPACE_TOKEN` and the second to `KEY_ENCRYPTION_SECRET`. Set `GOOGLE_API_KEY` only if the owner or invited members need hosted Gemini access.

```sh
python -c "import secrets; print(secrets.token_urlsafe(32))"
python -c "import secrets; print(secrets.token_hex(32))"
```

Keep both values out of Git. Members use their own username and password. A page reload locks a protected workspace again.

### Docker Compose

```sh
docker compose up --build --wait
```

Open [CodeMind](http://127.0.0.1:5173), choose **Create workspace**, and save the token shown once. Add your [Gemini key](https://aistudio.google.com/apikey), then upload a project. Sign back in with your account to regenerate a lost token. The deployment owner can choose **Use a workspace or owner token** and **Manage access** for [invitations](docs/deployment.md#invite-only-access). Check [readiness](http://127.0.0.1:5173/ready). Compose requires the token, publishes the frontend on loopback and keeps the backend on its internal network. See the [deployment guide](docs/deployment.md) before hosting it.

### Local development

Start the API in one terminal.

```sh
cd backend
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS or Linux users can instead run source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1
```

Start the UI in another terminal.

```sh
cd frontend
npm ci
npm run dev
```

Open [the local UI](http://127.0.0.1:5173). Vite proxies API calls to port 8000. Development mode with `ACCESS_MODE=shared` permits an empty workspace token for local use only. Keep unauthenticated development servers on loopback. For a single process, build with `npm run build` and restart FastAPI to serve the UI on port 8000.

## Working with an index

- Upload one ZIP, PDF, text, Markdown, Python, JavaScript, JSX, TypeScript, TSX, HTML, CSS, YAML or JSON file. ZIPs skip common dependency, build and version-control directories.
- Appending keeps previous documents, including earlier copies with the same name. To update a whole project, select **Replace index on upload** and submit its new ZIP.
- Select a question template, edit it and press Enter. Shift+Enter inserts a newline. Follow-up questions include up to three successful exchanges.
- **Clear chat** clears browser conversation state. **Clear my index** removes only your active collection. In shared mode **Clear shared index** affects everyone. Refresh to pick up changes made in other tabs.

### Upgrading from the pickle-based index

The new version leaves old FAISS and pickle files untouched and never deserializes them. **Re-upload original source files to build the new index.** Keep backups until the new index is verified. Legacy data and backups are outside the new reset operation. See [migration and recovery](docs/deployment.md#upgrading-and-recovery).

## Verification

Run these checks from the corresponding directories.

```sh
# backend
python -m ruff check app tests
python -m ruff format --check app tests
python -m pytest -q

# frontend
npm run lint
npm test
npm run build
```

Backend tests use isolated temporary workspaces and mock Gemini. Frontend tests cover request handling, history trimming and component rendering. CI starts a disposable self-service stack and runs `npm run test:workspace` with Chrome. The browser test creates an account and uses a dummy key. By default it expects an isolated test instance on port 5184. CI sets `CODEMIND_E2E_COMPOSE=1` to use its own temporary Compose stack on 5173.

### Live Docker test

With the backend development dependencies installed, run the following from the project root against a running, empty local Compose workspace. This test uses real Gemini quota for synthetic code, text and PDF content.

```sh
python backend/tests/live_stack.py --restart
```

The test checks the frontend assets, proxy, authorization, validation, indexing, retrieval, citations, follow-up answers and replacement. It refuses a nonempty index and uses revision checks when removing test documents. Omit `--restart` to skip the backend restart and persistence check. Keep the workspace idle during this test.

[API reference](docs/api.md) · [Architecture](docs/architecture.md) · [Deployment](docs/deployment.md) · [MIT license](LICENSE)

Built by [Sayana Chandra Sai Krishna](https://github.com/Shadow-07-07/).
