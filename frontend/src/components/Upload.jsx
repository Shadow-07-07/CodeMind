import { Loader2, UploadCloud } from "lucide-react";
import { useRef, useState } from "react";

const extensions = ".zip,.py,.js,.jsx,.ts,.tsx,.txt,.md,.json,.yaml,.yml,.css,.html,.pdf";

export default function Upload({ summary, busy, changeIndex, setError }) {
  const input = useRef(null);
  const [replace, setReplace] = useState(false);
  const [dragging, setDragging] = useState(false);
  const disabled = !!busy || !summary.configured;

  function select(files) {
    if (!files.length || disabled) return;
    if (files.length > 1) return setError("Upload one file or bundle multiple files in a ZIP.");
    const file = files[0];
    const suffix = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!extensions.split(",").includes(suffix)) return setError("Unsupported file type. Choose a source file, PDF or ZIP.");
    if (file.size > summary.max_upload_size_mb * 1024 * 1024) return setError("File exceeds the upload limit.");
    changeIndex(file, summary.chunks > 0 && (replace || !summary.compatible));
    setReplace(false);
  }

  return (
    <>
      <input ref={input} type="file" hidden accept={extensions} disabled={disabled}
        onChange={event => { select(event.target.files); event.target.value = ""; }} />
      <button disabled={disabled} onClick={() => input.current.click()}
        onDragOver={event => { event.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={event => { event.preventDefault(); setDragging(false); select(event.dataTransfer.files); }}
        className={`flex w-full flex-col items-center rounded-xl border border-dashed py-6 text-center transition hover:border-brand-400 hover:bg-brand-500/10 ${dragging ? "border-brand-400 bg-brand-500/10" : "border-slate-600 bg-ink/40"}`}>
        {busy === "upload" ? <Loader2 className="animate-spin text-brand-300"/> : <UploadCloud className="text-brand-300" />}
        <span className="mt-3 text-sm font-medium">{busy === "upload" ? "Indexing files…" : "Drop a file or browse"}</span>
        <span className="mt-1 text-xs text-slate-400">ZIP, source, PDF or text · {summary.max_upload_size_mb} MB</span>
      </button>
      {summary.chunks > 0 && <label className="mt-3 flex items-center gap-2 text-xs text-slate-300">
        <input type="checkbox" disabled={disabled || !summary.compatible} checked={replace || !summary.compatible}
          onChange={event => setReplace(event.target.checked)} className="accent-indigo-500" />
        Replace index on upload
      </label>}
    </>
  );
}
