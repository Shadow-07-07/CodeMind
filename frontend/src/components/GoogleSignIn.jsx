import { useEffect, useRef, useState } from "react";

let googleScript;

function loadGoogle() {
  if (!googleScript) {
    googleScript = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.onload = () => resolve(window.google.accounts.id);
      script.onerror = () => { googleScript = null; reject(new Error("Unable to load Google")); };
      document.head.appendChild(script);
    });
  }
  return googleScript;
}

export default function GoogleSignIn({ clientId, onSubmit, busy }) {
  const host = useRef(null);
  const submit = useRef(null);
  const [failed, setFailed] = useState(false);
  submit.current = busy ? null : onSubmit;

  useEffect(() => {
    let live = true;
    const target = host.current;
    loadGoogle().then(id => {
      if (!live) return;
      const nonce = Array.from(crypto.getRandomValues(new Uint8Array(24)), b => b.toString(16).padStart(2, "0")).join("");
      id.initialize({
        client_id: clientId, nonce, auto_select: false,
        callback: ({ credential }) => {
          if (live && credential) submit.current?.({ credential, nonce });
        },
      });
      id.renderButton(target, { theme: "filled_black", text: "continue_with", size: "large", width: Math.min(target.clientWidth, 320) });
    }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; target.replaceChildren(); };
  }, [clientId]);

  return <div className="mt-4 border-t border-line pt-4">
    <div ref={host} className={busy ? "pointer-events-none opacity-50" : ""}/>
    {failed && <p role="alert" className="text-xs text-amber-300">Google sign-in is unavailable. Reload to retry.</p>}
  </div>;
}
