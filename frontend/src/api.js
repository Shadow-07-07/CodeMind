import axios from "axios";

export function resolveApiBaseUrl(url = import.meta.env?.VITE_API_URL) {
  return url?.trim().replace(/\/+$/, "") || "";
}

const api = axios.create({ baseURL: resolveApiBaseUrl(), timeout: 120000 });

export function invitationLink(origin, { username, code }) {
  return `${origin}/#invite=${username}.${code}`;
}

export function parseInvitation(hash) {
  const match = /^#invite=([a-z0-9][a-z0-9_-]{2,31})\.([\w-]{43})$/.exec(hash);
  return match ? { username: match[1], code: match[2] } : null;
}

export async function signIn(credentials) {
  const route = credentials.credential ? "google" : credentials.code ? "accept" : credentials.workspace_name ? "register" : "login";
  return (await api.post("/auth/" + route, credentials)).data;
}

export const updateKey = async key => (await api.post("/auth/personal/key", { key })).data;
export const updateName = async workspace_name => (await api.post("/auth/personal/name", { workspace_name })).data;
export const rotateToken = async () => (await api.post("/auth/personal/token")).data.workspace_token;

export const signOut = () => api.post("/auth/logout");
export const getMembers = async () => (await api.get("/auth/members")).data;
export const createInvite = async username => (await api.post("/auth/invite", { username })).data;
export const revokeMember = id => api.post("/auth/revoke", { id });

export function setToken(token) {
  if (token) api.defaults.headers.common.Authorization = `Bearer ${token}`;
  else delete api.defaults.headers.common.Authorization;
}

export function errorMessage(error) {
  const { data, headers, status } = error.response || {};
  if (status === 413 && !data?.detail) return "Upload too large. Try a smaller file.";
  if (typeof data?.detail === "string") {
    const id = headers?.["x-request-id"];
    return status >= 500 && id ? `${data.detail} Request ID ${id}` : data.detail;
  }
  if (error.code === "ECONNABORTED") return "Request timed out. Refresh the workspace before retrying.";
  return "Could not reach CodeMind. Check your connection and retry.";
}

export function recentHistory(messages) {
  const history = [];
  for (let i = 1; i < messages.length; i++) {
    const answer = messages[i];
    if (answer.role === "assistant" && !answer.isError && messages[i - 1].role === "user") {
      history.push(messages[i - 1], answer);
    }
  }
  return history.slice(-6).map(({ role, content }) => ({ role, content: content.slice(0, 8000) }));
}

function revisionHeaders(revision) {
  return { "X-Workspace-Revision": revision || "empty" };
}

export async function uploadFile(file, reset, revision) {
  const data = new FormData();
  data.append("file", file);
  return (await api.post("/upload", data, { params: { reset }, headers: revisionHeaders(revision) })).data;
}

export async function resetIndex(revision) {
  return (await api.post("/upload/reset", null, { headers: revisionHeaders(revision) })).data;
}

export async function askQuestion(question, history, signal, revision) {
  return (await api.post("/query", { question, history }, { signal, headers: revisionHeaders(revision) })).data;
}

export async function workspace(signal) {
  // A sleeping API can take over a minute to answer the first request.
  const { data } = await api.get("/workspace", { signal, timeout: 90000 });
  if (!Number.isInteger(data?.chunks)) throw new Error("Unexpected response");
  return data;
}
