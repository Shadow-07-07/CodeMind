import { useCallback, useEffect, useState } from "react";
import { Loader2, RefreshCw } from "lucide-react";
import { errorMessage, parseInvitation, resetIndex, setToken, signIn, signOut, uploadFile, workspace } from "./api";
import AccessDialog from "./components/AccessDialog";
import SignIn from "./components/SignIn";
import WorkspaceSettings from "./components/WorkspaceSettings";
import Chat from "./components/Chat";
import Navbar from "./components/Navbar";
import Sidebar from "./components/Sidebar";

export default function App() {
  const [summary, setSummary] = useState(null);
  const [locked, setLocked] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [activePrompt, setActivePrompt] = useState("");
  const [draft, setDraft] = useState("");
  const [chatId, setChatId] = useState(0);
  const [upload, setUpload] = useState(null);
  const [invites, setInvites] = useState(false);
  const [selfService, setSelfService] = useState(false);
  const [googleClient, setGoogleClient] = useState("");
  const [newToken, setNewToken] = useState("");
  const [managing, setManaging] = useState(false);
  const [invitation, setInvitation] = useState(() =>
    typeof window === "undefined" ? null : parseInvitation(window.location.hash)
  );

  const clearChat = useCallback(() => {
    setDraft("");
    setActivePrompt("");
    setChatId(id => id + 1);
  }, []);

  const lock = useCallback(() => {
    setNewToken("");
    setManaging(false);
    setToken("");
    setLocked(true);
    setSummary(null);
    setAuthenticated(false);
    setUpload(null);
    setError("");
    setSidebarOpen(false);
    clearChat();
  }, [clearChat]);

  const refresh = useCallback(async (signal, token) => {
    setBusy("refresh");
    setError("");
    if (token) setToken(token);
    try {
      const data = await workspace(signal);
      if (signal?.aborted) return;
      setSummary(data);
      setLocked(false);
      setUpload(null);
      if (token) setAuthenticated(true);
      return data;
    } catch (err) {
      if (signal?.aborted) return;
      if (token) setToken("");
      if (err.response?.status === 401) {
        const mode = err.response.headers["x-access-mode"];
        setInvites(["invites", "self_service"].includes(mode));
        setSelfService(mode === "self_service");
        setGoogleClient(err.response.headers["x-google-client-id"] || "");
        lock();
        if (!token) return;
      }
      setError(errorMessage(err));
    } finally {
      if (!signal?.aborted) setBusy("");
    }
  }, [lock]);

  useEffect(() => {
    if (window.location.hash.startsWith("#invite=")) {
      window.history.replaceState(null, "", window.location.pathname);
    }
    const controller = new AbortController();
    refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  useEffect(() => {
    const close = event => { if (event.key === "Escape") setSidebarOpen(false); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, []);

  async function unlock(input) {
    if (typeof input === "string") return refresh(undefined, input);
    setBusy("login");
    setError("");
    try {
      const { token, workspace_token } = await signIn(input);
      setInvitation(null);
      const account = await refresh(undefined, token);
      if (workspace_token && account?.can_manage) {
        setNewToken(workspace_token);
        setManaging(true);
      }
    } catch (err) {
      setError(errorMessage(err));
      setBusy("");
    }
  }

  async function leave() {
    const pending = summary.username && !summary.owner && summary.can_manage !== false ? signOut() : null;
    setInvitation(null);
    lock();
    if (pending) {
      try { await pending; }
      catch { setError("Locked locally. Could not confirm session revocation."); }
    }
  }

  async function changeIndex(file, replace = false) {
    if (busy) return;
    if (!file && !window.confirm("Delete all indexed content and clear this chat?")) return;
    if (file && replace && !window.confirm("Replace the entire index with this upload?")) return;
    setError("");
    setBusy(file ? "upload" : "reset");
    try {
      if (file) {
        const result = await uploadFile(file, replace, summary.revision);
        setSummary(result.workspace);
        setUpload(result);
      } else {
        await resetIndex(summary.revision);
        setSummary({ ...summary, documents: 0, chunks: 0, compatible: true, revision: null });
        setUpload(null);
      }
      if (!file) clearChat();
      setSidebarOpen(false);
    } catch (err) {
      if (err.response?.status === 401) lock();
      setError(errorMessage(err));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-ink text-slate-100">
      <Navbar {...{ summary, sidebarOpen, setSidebarOpen, busy }}
        onRefresh={() => refresh()} onLock={authenticated ? leave : null} onManage={() => setManaging(true)} />
      {managing && summary?.owner && <AccessDialog onClose={() => setManaging(false)} onLock={lock} />}
      {managing && summary?.can_manage && <WorkspaceSettings summary={summary} initialToken={newToken}
        onClose={() => { setNewToken(""); setManaging(false); }} onLock={lock}
        onUpdate={fields => setSummary(previous => previous && ({ ...previous, ...fields }))} />}
      {!summary ? (
        <main className="grid flex-1 place-items-center overflow-auto p-5">
          {locked ? (
            <SignIn {...{ invites, invitation, busy, error, setError, selfService, googleClient }} onSubmit={unlock} />
          ) : error ? (
            <div className="text-center text-sm text-slate-300">
              <p role="alert">{error}</p>
              <button className="mt-4 inline-flex gap-2 text-brand-300" onClick={() => refresh()}><RefreshCw size={16}/> Retry connection</button>
            </div>
          ) : <div role="status" className="text-center text-sm text-slate-300">
            <Loader2 className="mx-auto mb-3 animate-spin text-brand-300" />
            Connecting to CodeMind…
            <p className="mt-2 text-xs text-slate-400">The first connection after inactivity can take a minute.</p>
          </div>}
        </main>
      ) : (
        <div className="relative flex min-h-0 flex-1">
          {sidebarOpen && <button aria-label="Close sidebar" onClick={() => setSidebarOpen(false)}
            className="absolute inset-0 z-10 bg-black/60 lg:hidden" />}
          <Sidebar {...{ summary, busy, upload, error, setError, changeIndex }}
            isOpen={sidebarOpen} onSelectPrompt={prompt => { setActivePrompt(prompt); setSidebarOpen(false); }} />
          <Chat key={chatId + "-" + summary.revision} indexedSummary={summary}
            question={draft} setQuestion={setDraft}
            isReady={summary.configured && summary.compatible && summary.chunks > 0 && !busy}
            activePrompt={activePrompt} onPromptConsumed={() => setActivePrompt("")}
            onLock={lock} onOpenSidebar={() => setSidebarOpen(true)} onClear={clearChat} />
        </div>
      )}
    </div>
  );
}
