import { CodeXml, Lock, Menu, RefreshCw, Settings, UserPlus, X } from "lucide-react";

export default function Navbar({ summary, sidebarOpen, setSidebarOpen, busy, onRefresh, onLock, onManage }) {
  return (
    <header className="z-30 flex h-16 shrink-0 items-center justify-between border-b border-line bg-surface px-4 sm:px-6">
      <div className="flex items-center gap-3">
        {summary && (
          <button aria-label="Toggle sidebar" aria-expanded={sidebarOpen} onClick={() => setSidebarOpen(!sidebarOpen)}
            className="p-1 text-slate-300 lg:hidden">{sidebarOpen ? <X size={20}/> : <Menu size={20}/>}</button>
        )}
        <div className="grid size-8 place-items-center rounded-lg bg-brand-500 text-white"><CodeXml size={22} /></div>
        <span className="text-lg font-semibold tracking-tight">CodeMind</span>
        <span className="ml-2 hidden max-w-48 truncate border-l border-line pl-5 text-sm text-slate-400 md:block">{summary?.workspace_name || summary?.username || "Developer workspace"}</span>
      </div>
      {summary && (
        <div className="flex items-center gap-1 text-xs text-slate-300 sm:gap-3">
          <span className="hidden items-center gap-2 lg:flex">
            <span className={`size-2 rounded-full ${summary.configured && summary.compatible ? "bg-emerald-400" : "bg-amber-400"}`} />
            {summary.configured ? summary.chat_model : "Setup required"}
          </span>
          <button disabled={!!busy} title="Refresh workspace" aria-label="Refresh workspace" onClick={onRefresh}
            className="rounded-lg p-2 hover:bg-panel"><RefreshCw size={16} className={busy === "refresh" ? "animate-spin" : ""} /></button>
          {summary.can_manage && <button disabled={!!busy} onClick={onManage} aria-label="Workspace settings"
            className="inline-flex items-center gap-2 rounded-lg bg-brand-600 px-3 py-2 text-white"><Settings size={16}/><span className="hidden sm:inline">Workspace settings</span></button>}
          {summary.owner && <button disabled={!!busy} aria-label="Manage access" onClick={onManage}
            className="inline-flex items-center gap-2 rounded-lg bg-brand-600 px-3 py-2 text-white"><UserPlus size={16}/><span className="hidden sm:inline">Manage access</span></button>}
          {onLock && <button disabled={!!busy} onClick={onLock} aria-label="Lock workspace" className="inline-flex items-center gap-2 rounded-lg border border-line px-3 py-2"><Lock size={14} /><span className="hidden sm:inline">Lock</span></button>}
        </div>
      )}
    </header>
  );
}
