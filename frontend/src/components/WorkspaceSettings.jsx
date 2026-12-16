import { useEffect, useRef, useState } from "react";
import { Check, Copy, KeyRound, RefreshCw, X } from "lucide-react";
import { errorMessage, rotateToken, updateKey, updateName } from "../api";

const input = "w-full min-w-0 rounded-lg border border-line bg-ink px-3 py-2 text-sm";
const button = "shrink-0 rounded-lg bg-brand-600 px-3 py-2 text-sm font-medium text-white hover:bg-brand-500";
const hint = "mt-2 text-xs leading-relaxed text-slate-400";

export default function WorkspaceSettings({ summary, initialToken, onClose, onLock, onUpdate }) {
  const dialog = useRef(null);
  const [token, setToken] = useState(initialToken);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const panel = dialog.current;
    panel.showModal();
    return () => panel.close();
  }, []);

  async function change(action, confirmation) {
    setBusy(true);
    setMessage("");
    setError("");
    try {
      await action();
      setMessage(confirmation);
    } catch (err) {
      if (err.response?.status === 401) onLock();
      else setError(errorMessage(err));
    } finally { setBusy(false); }
  }

  function saveKey(event) {
    event.preventDefault();
    const field = event.currentTarget.elements.namedItem("gemini-key");
    change(async () => {
      onUpdate(await updateKey(field.value.trim()));
      field.value = "";
    }, "Gemini key saved. Upload a file to start indexing.");
  }

  function regenerate() {
    if (!window.confirm("Regenerate your workspace token? The old token will stop working immediately.")) return;
    change(async () => {
      setToken(await rotateToken());
      setCopied(false);
    }, "Token regenerated. Save the new value before closing.");
  }

  return (
    <dialog ref={dialog} aria-labelledby="settings-title" onCancel={event => {
      event.preventDefault();
      if (!busy) onClose();
    }} className="w-[calc(100%-2rem)] max-w-lg rounded-2xl border border-line bg-surface p-5 text-sm text-slate-100 backdrop:bg-black/70 sm:p-6">
      <div className="flex items-center justify-between gap-4">
        <h2 id="settings-title" className="text-lg font-semibold">{initialToken ? "Your workspace is ready" : "Workspace settings"}</h2>
        <button aria-label="Close settings" disabled={busy} onClick={onClose}><X size={18}/></button>
      </div>
      <p className="mt-1 break-all text-xs text-slate-400">{summary.username} · {summary.documents} documents · {summary.chunks} chunks</p>
      <fieldset disabled={busy} className="min-w-0 divide-y divide-line">
        <form className="py-5" onSubmit={event => {
          event.preventDefault();
          const name = event.currentTarget.elements.namedItem("workspace-name").value.trim();
          if (!name) return setError("Enter a workspace name.");
          change(async () => onUpdate(await updateName(name)), "Name saved.");
        }}>
          <label htmlFor="workspace-name">Workspace name</label>
          <div className="mt-2 flex gap-2">
            <input id="workspace-name" required maxLength={64} defaultValue={summary.workspace_name} className={input}/>
            <button className={button}>Rename</button>
          </div>
        </form>
        <section className="py-5">
          <div className="flex items-center justify-between gap-2">
            <h3 className="flex items-center gap-2"><KeyRound size={16} className="text-brand-300"/> Workspace token</h3>
            <button onClick={regenerate} className="flex items-center gap-1 text-xs text-brand-300"><RefreshCw size={13}/> Regenerate</button>
          </div>
          {token && <div className="mt-3 flex gap-2">
            <input className={input + " font-mono"} aria-label="New workspace token" readOnly value={token} onFocus={e=>e.target.select()}/>
            <button className={button + " flex items-center gap-1"} onClick={async () => {
              try { await navigator.clipboard.writeText(token); setCopied(true); }
              catch { setError("Select the token and copy it manually."); }
            }}>{copied ? <Check size={14}/> : <Copy size={14}/>}{copied ? "Copied" : "Copy"}</button>
          </div>}
          <p className={hint}>{token ? "Save this token now. It is shown once. " : ""}It grants project and API access. Keep it private.</p>
        </section>
        <form onSubmit={saveKey} method="post" className="pt-5">
          <div className="flex items-center justify-between">
            <label htmlFor="gemini-key">Personal Gemini API key</label>
            <span className={summary.configured ? "text-xs text-emerald-300" : "text-xs text-amber-300"}>{summary.configured ? "Saved" : "Required"}</span>
          </div>
          <div className="mt-2 flex gap-2">
            <input required id="gemini-key" autoComplete="off" type="password" minLength={20} maxLength={256}
              placeholder={summary.configured ? "Paste a replacement key" : "Paste your Gemini key"} className={input}/>
            <button className={button}>{summary.configured ? "Replace" : "Save key"}</button>
          </div>
          <p className={hint}>The server encrypts this key for storage. Uploads and questions use your Google project’s quota. <a className="text-brand-300 underline" href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">Get a key</a></p>
          {summary.configured && <button type="button" className="mt-2 text-xs text-rose-300" onClick={()=>{
            if (window.confirm("Remove the key and pause uploads and questions? Your index will remain.")) change(async()=>onUpdate(await updateKey(null)), "Gemini key removed.");
          }}>Remove key</button>}
        </form>
      </fieldset>
      {error && <p role="alert" className="mt-3 text-rose-300">{error}</p>}
      {message && <p role="status" className="mt-3 text-emerald-300">{message}</p>}
      <button onClick={onClose} disabled={busy} className="mt-5 w-full rounded-lg border border-line py-2 hover:bg-panel">{summary.configured ? "Open workspace" : "Set up later"}</button>
    </dialog>
  );
}
