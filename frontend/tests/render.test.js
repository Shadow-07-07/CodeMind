import { after, test } from "node:test";
import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

const vite = await createServer({
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true },
  appType: "custom",
});
after(() => vite.close());

async function render(component, props) {
  const { default: Component } = await vite.ssrLoadModule("/src/" + component + ".jsx");
  return renderToStaticMarkup(createElement(Component, props));
}

test("the application renders a connection state before receiving any index details", async () => {
  assert.match(await render("App"), /Connecting/);
});

test("the empty workspace prevents submission and offers file upload", async () => {
  const html = await render("components/Chat", { indexedSummary: { chunks: 0 } });
  assert.match(html, /Add files/);
  assert.match(html, /<button[^>]+disabled=""[^>]*><span>Ask CodeMind/);
});

test("the shared index shows server limits and totals", async () => {
  const summary = { configured: true, compatible: true, documents: 4, chunks: 29, engine: "NumPy", max_upload_size_mb: 17 };
  const html = await render("components/Sidebar", { summary });
  assert.match(html, /17 MB/);
  assert.match(html, /NumPy/);
  assert.match(html, />29</);
  assert.match(html, /Replace index/);
  assert.match(html, /Clear shared index/);
});

test("members see private workspace controls and only the owner sees invitations", async () => {
  const summary = { username: "sam", owner: false, configured: true, compatible: true, documents: 1, chunks: 2 };
  const html = await render("components/Sidebar", { summary });
  assert.match(html, /Private index/);
  assert.match(html, /Clear my index/);
  assert.doesNotMatch(html, /shared index/i);
  assert.doesNotMatch(await render("components/Navbar", { summary }), /Manage access/);
  assert.match(await render("components/Navbar", { summary: { ...summary, owner: true } }), /Manage access/);
});

test("only an invitation opens account setup", async () => {
  const login = await render("components/SignIn", { invites: true });
  assert.match(login, /Sign in/);
  assert.doesNotMatch(login, /Create account/);
  const join = await render("components/SignIn", { invites: true, invitation: { username: "sam", code: "secret-invite" } });
  assert.match(join, /Create account/);
  assert.doesNotMatch(join, /secret-invite/);
  assert.match(await render("components/SignIn", { invites: false }), /Workspace token/);
});

test("self-service signup and settings are only available to the intended roles", async () => {
  const html = await render("components/SignIn", { invites: true, selfService: true });
  assert.match(html, /Create workspace/);
  const summary = { personal: true, workspace_name: "Demo", username: "sam", configured: true };
  assert.doesNotMatch(await render("components/Navbar", { summary }), /Workspace settings/);
  assert.match(await render("components/Navbar", { summary: { ...summary, can_manage: true } }), /Workspace settings/);
  const settings = await render("components/WorkspaceSettings", { summary });
  assert.match(settings, /Regenerate/);
  assert.match(settings, /Remove key/);
  assert.doesNotMatch(settings, /New workspace token/);
});
