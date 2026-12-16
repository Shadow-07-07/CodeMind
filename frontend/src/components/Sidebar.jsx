import { Database, FileCode2, MessagesSquare, Trash2 } from "lucide-react";
import Upload from "./Upload";

const prompts = [
  ["Entry points", "Where does this application start, and what happens during initialization?"],
  ["Data flow", "Trace a request from the user interface to persistent storage."],
  ["Test coverage", "Which important behaviors appear untested? Suggest specific test cases."],
  ["Dependencies", "Which dependencies are essential and what does each one do?"],
];

export default function Sidebar({ isOpen, summary, busy, upload, error, setError, changeIndex, onSelectPrompt }) {
  return (
    <aside className={`absolute inset-y-0 left-0 z-20 w-80 max-w-[92vw] shrink-0 overflow-auto border-r border-line bg-surface p-5 lg:static lg:block ${isOpen ? "block" : "hidden"}`}>
      <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold"><FileCode2 size={17} className="text-brand-300"/>Project files</h2>
      <Upload {...{ summary, busy, changeIndex, setError }} />
      <div aria-live="polite" className="mt-3 break-words text-xs leading-relaxed">
        {error ? <p role="alert" className="text-rose-300">{error}</p> :
          upload && <p className="text-emerald-300">Indexed {upload.filename} · {upload.documents} {upload.documents === 1 ? "file" : "files"}</p>}
        {!summary.configured && <p className="text-amber-300">{summary.personal ? "Sign in with your account to add a Gemini key in Workspace settings." : "Set a Gemini key on the server and refresh the workspace."}</p>}
        {!summary.compatible && <p className="text-amber-300">Embedding model changed. Replace the index to continue.</p>}
      </div>
      <section className="mt-4 border-y border-line py-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold"><Database size={16} className="text-brand-300" />{summary.username ? "Private index" : "Shared index"}
          <span className="ml-auto font-mono text-[11px] font-normal text-slate-400">{summary.engine}</span>
        </h2>
        <dl className="my-3 grid grid-cols-2 divide-x divide-line rounded-xl border border-line bg-ink/60 py-2">
          {[["Documents", summary.documents], ["Chunks", summary.chunks]].map(([label, count]) =>
            <div key={label} className="flex flex-col-reverse px-4">
              <dt className="text-xs text-slate-400">{label}</dt>
              <dd className="mb-1 text-xl font-semibold tabular-nums">{count.toLocaleString()}</dd>
            </div>
          )}
        </dl>
        {summary.chunks > 0 && <button disabled={!!busy} onClick={() => changeIndex(null)}
          className="flex items-center gap-2 text-xs text-slate-400 hover:text-rose-300"><Trash2 size={14}/>{summary.username ? "Clear my index" : "Clear shared index"}</button>}
        <p className="mt-3 text-xs leading-relaxed text-slate-400">
          Gemini processes files and questions. Remove secrets before uploading. {summary.username ? "Your index is separate from other members’ projects." : "Everyone with workspace access can query or clear this index."}
        </p>
      </section>
      <h2 className="mb-2 mt-4 flex items-center gap-2 text-sm font-semibold"><MessagesSquare size={16} className="text-brand-300" />Question templates</h2>
      {prompts.map(([label, prompt]) => (
        <button key={label} onClick={() => onSelectPrompt(prompt)} title={prompt}
          className="block w-full rounded-lg px-2 py-1.5 text-left text-sm text-slate-300 hover:bg-panel hover:text-white">
          {label}
        </button>
      ))}
    </aside>
  );
}
