import assert from "node:assert/strict";
import test from "node:test";
import { errorMessage, invitationLink, parseInvitation, recentHistory, resolveApiBaseUrl } from "../src/api.js";

test("invites stay in the URL fragment and accept only a username and one code", () => {
  const invitation = { username: "sam-01", code: "x".repeat(43) };
  const url = new URL(invitationLink("https://example.test", invitation));
  assert.equal(url.pathname + url.search, "/");
  assert.deepEqual(parseInvitation(url.hash), invitation);
  assert.equal(parseInvitation(url.hash + "&extra"), null);
  assert.equal(parseInvitation("#invite=alex.short"), null);
});

test("default requests remain on the current origin", () => {
  assert.equal(resolveApiBaseUrl(), "");
  assert.equal(resolveApiBaseUrl(" https://example.test/api/ "), "https://example.test/api");
});

test("validation arrays and proxy HTML are never rendered as messages", () => {
  const response = { data: { detail: [{ msg: "bad" }] } };
  assert.equal(typeof errorMessage({ response }), "string");
  assert.match(errorMessage({ response: { status: 413, data: "<html>" } }), /large/);
});

test("history includes only the last three successful pairs without sources", () => {
  const messages = [1, 2, 3, 4, 5].flatMap(i => [
    { role: "user", content: String(i) },
    { role: "assistant", content: "x".repeat(9000), sources: ["secret"], isError: i === 4 },
  ]);
  const history = recentHistory(messages);
  assert.deepEqual(history.filter(m => m.role === "user").map(m => m.content), ["2", "3", "5"]);
  assert.equal(history[1].content.length, 8000);
  assert.equal(history.length, 6);
  assert.ok(!("sources" in history[1]));
});
