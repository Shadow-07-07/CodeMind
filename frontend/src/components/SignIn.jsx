import { useState } from "react";
import GoogleSignIn from "./GoogleSignIn";
import { LockKeyhole } from "lucide-react";

const field = "mt-2 w-full rounded-lg border border-line bg-ink px-3 py-2 text-sm";

export default function SignIn({ invites, selfService, googleClient, invitation, busy, error, setError, onSubmit }) {
  const [selection, setSelection] = useState(null);
  const mode = !invites ? "token" : selection || (invitation ? "accept" : "login");
  const token = mode === "token";
  const joining = mode === "accept";
  const registering = mode === "register";
  const creating = joining || registering;
  const title = registering ? "Create your workspace" : joining ? "Set up your workspace" : !token ? "Sign in" : selfService ? "Token access" : invites ? "Owner access" : "Unlock workspace";

  function submit(event) {
    event.preventDefault();
    if (busy) return;
    const fields = event.currentTarget.elements;
    if (token) {
      const value = fields.namedItem("workspace-token").value.trim();
      if (!value) return setError("Enter a workspace token.");
      return onSubmit(value);
    }
    const password = fields.namedItem("password").value;
    if (creating && password !== fields.namedItem("confirm").value) return setError("Passwords must match.");
    if (registering) {
      const workspace_name = fields.namedItem("workspace-name").value.trim();
      if (!workspace_name) return setError("Enter a workspace name.");
      return onSubmit({ username: fields.namedItem("username").value.trim(), workspace_name, password });
    }
    onSubmit(joining ? { ...invitation, password } : { username: fields.namedItem("username").value.trim(), password });
  }

  return (
    <form key={mode} method="post" onSubmit={submit} onChange={() => setError("")}
      className="w-full max-w-sm rounded-2xl border border-line bg-surface p-7">
      <LockKeyhole className="mb-5 text-brand-300" />
      <h1 className="text-xl font-semibold">{title}</h1>
      {token ? (
        <>
          <label className="mt-5 block text-sm text-slate-300">Workspace token
            <input required id="workspace-token" type="password" autoComplete="current-password"
              onInvalid={() => setError("Enter a workspace token.")} className={field} />
          </label>
          <p className="mt-2 text-xs text-slate-400">
            {selfService ? "Enter your personal workspace token or a configured owner token." : invites ? "Only the deployment owner should use this token." : "Use the shared token provided by your operator."} Never enter a Gemini key here.
          </p>
        </>
      ) : (
        <>
          <p className="mt-2 text-sm text-slate-400">
            {registering ? "Create a private index and use your own Gemini API key. Choose a password of at least 15 characters." : selfService && !joining ? "Sign in to your private workspace." : joining ? "Choose a password of at least 15 characters for your private workspace." : "New here? Open the invitation link from your workspace owner."}
          </p>
          {registering && <label className="mt-4 block text-sm text-slate-300">Workspace name
            <input required id="workspace-name" maxLength={64} placeholder="My project" className={field} />
          </label>}
          <label className="mt-5 block text-sm text-slate-300">Username
            <input required id="username" autoComplete="username" readOnly={joining} defaultValue={joining ? invitation.username : ""}
              title="Use 3–32 letters, numbers, hyphens or underscores. Start with a letter or digit." pattern="[A-Za-z0-9][A-Za-z0-9_\-]{2,31}" className={field} />
          </label>
          <label className="mt-4 block text-sm text-slate-300">Password
            <input required id="password" type="password" autoComplete={creating ? "new-password" : "current-password"}
              minLength={creating ? 15 : 1} maxLength={128} className={field} />
          </label>
          {creating && <label className="mt-4 block text-sm text-slate-300">Confirm password
            <input required id="confirm" type="password" autoComplete="new-password" maxLength={128} className={field} />
          </label>}
        </>
      )}
      {error && <p role="alert" className="mt-4 text-sm text-rose-300">{error}</p>}
      <button type="submit" disabled={!!busy} className="mt-6 w-full rounded-lg bg-brand-600 p-2 text-sm font-medium">
        {busy ? "Connecting…" : token ? "Unlock" : registering ? "Create workspace" : joining ? "Create account" : "Sign in"}
      </button>
      {selfService && mode === "login" && <button type="button" disabled={!!busy} onClick={() => {
        setError("");
        setSelection("register");
      }} className="mt-3 w-full rounded-lg border border-line py-2 text-sm hover:bg-panel">Create workspace</button>}
      {selfService && googleClient && (mode === "login" || registering) &&
        <GoogleSignIn clientId={googleClient} onSubmit={onSubmit} busy={busy}/>}
      {invites && <button type="button" disabled={!!busy} onClick={() => {
        setError("");
        setSelection(mode === "login" ? "token" : "login");
      }} className="mt-4 w-full text-sm text-brand-300 hover:underline">
        {mode !== "login" ? "Back to sign in" : selfService ? "Use a workspace or owner token" : "Owner access"}
      </button>}
    </form>
  );
}
