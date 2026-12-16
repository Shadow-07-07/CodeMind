import { useEffect, useRef, useState } from "react";
import { Copy, X } from "lucide-react";
import { createInvite, errorMessage, getMembers, invitationLink, revokeMember } from "../api";

export default function AccessDialog({ onClose, onLock }) {
  const dialog = useRef(null);
  const [members, setMembers] = useState([]);
  const [link, setLink] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const panel = dialog.current;
    panel.showModal();
    let active = true;
    getMembers().then(data => {
      if (active) setMembers(data);
    }).catch(err => {
      if (!active) return;
      if (err.response?.status === 401) onLock();
      else setError(errorMessage(err));
    }).finally(() => { if (active) setBusy(false); });
    return () => { active = false; panel.close(); };
  }, [onLock]);

  async function update(action) {
    setBusy(true);
    setError("");
    setCopied(false);
    setLink("");
    try {
      await action();
      setMembers(await getMembers());
    } catch (err) {
      if (err.response?.status === 401) onLock();
      else setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  function add(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const username = form.elements.username.value.trim();
    update(async () => {
      const invite = await createInvite(username);
      setLink(invitationLink(window.location.origin, invite));
      form.reset();
    });
  }

  return (
    <dialog ref={dialog} onCancel={onClose} aria-labelledby="access-title"
      className="w-full max-w-lg rounded-2xl border border-line bg-surface p-6 text-sm text-slate-100 backdrop:bg-black/70">
      <div className="flex items-center justify-between">
        <h2 id="access-title" className="text-lg font-semibold">Manage access</h2>
        <button onClick={onClose} aria-label="Close" className="rounded p-1 hover:bg-panel"><X size={18}/></button>
      </div>
      <p className="mt-2 text-slate-400">Invited members use your Gemini quota. Self-service accounts use their own keys.</p>
      <form onSubmit={add} className="mt-5">
        <label htmlFor="username">New member’s username</label>
        <div className="mt-2 flex flex-wrap gap-2">
          <input id="username" required minLength={3} maxLength={32} placeholder="e.g. alex"
            pattern="[A-Za-z0-9][A-Za-z0-9_\-]{2,31}" autoComplete="off"
            className="min-w-0 flex-1 rounded-lg border border-line bg-ink px-3 py-2" />
          <button disabled={busy} className="rounded-lg bg-brand-600 px-3 py-2">Create invite</button>
        </div>
        <p className="mt-2 text-xs text-slate-400">Use 3–32 letters, digits, hyphens or underscores. Start with a letter or digit.</p>
      </form>
      {link && <section className="mt-4 rounded-lg border border-line bg-ink p-3">
        <p className="text-xs text-slate-300">Send this link privately. It works once, expires in 24 hours and is shown only here.</p>
        <div className="mt-2 flex items-center gap-3">
          <input readOnly aria-label="Invitation link" value={link} onFocus={event => event.target.select()}
            className="min-w-0 flex-1 rounded bg-panel p-2 text-xs" />
          <button className="flex items-center gap-1 text-brand-300" onClick={async () => {
            try { await navigator.clipboard.writeText(link); setCopied(true); }
            catch { setError("Select the invitation link and copy it manually."); }
          }}><Copy size={14}/>{copied ? "Copied" : "Copy"}</button>
        </div>
      </section>}
      {error && <p role="alert" className="mt-4 text-rose-300">{error}</p>}
      <h3 className="mb-2 mt-6 font-medium">Members and pending invitations</h3>
      {!busy && !members.length && <p className="text-slate-400">No members yet.</p>}
      {members.map(member => (
        <div key={member.id} className="flex items-center justify-between gap-3 border-t border-line py-3">
          <div className="min-w-0 break-all">{member.username}
            <p className="text-xs text-slate-400">{member.expires ? "Pending · expires " + new Date(member.expires * 1000).toLocaleString() : member.personal ? "Personal key" : "Active"}</p>
          </div>
          <button disabled={busy} className="text-rose-300" onClick={() => {
            const message = member.expires ? "Cancel this invitation?" :
              "Revoke access for " + member.username + "? They will lose access to this index. A new invite creates an empty workspace.";
            if (window.confirm(message)) update(() => revokeMember(member.id));
          }}>{member.expires ? "Cancel" : "Revoke"}</button>
        </div>
      ))}
    </dialog>
  );
}
