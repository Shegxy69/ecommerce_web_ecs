import test from "node:test";
import assert from "node:assert/strict";
import { fetchProfile, fetchSavedBag, fetchUpdates, getGuestToken, saveBag, saveProfile } from "../src/sessions.js";

test("private guest sessions are random, persistent, and degrade safely without storage", () => {
  const values = new Map();
  const storage = { getItem: (key) => values.get(key), setItem: (key, value) => values.set(key, value) };
  const token = getGuestToken(storage);
  assert.match(token, /^[a-f0-9]{64}$/);
  assert.equal(getGuestToken(storage), token);
  assert.equal(getGuestToken({ getItem: () => { throw new Error("disabled"); } }), null);
});

test("saved bags send revisions and quantities, never browser prices", async () => {
  const token = "a".repeat(64);
  const response = await saveBag(token, { 1: 2 }, "revision-1", async (url, options) => {
    assert.equal(url, "/cart");
    assert.equal(options.headers.Authorization, `Bearer ${token}`);
    assert.deepEqual(JSON.parse(options.body), { items: [{ product_id: 1, quantity: 2 }], revision: "revision-1" });
    return { ok: true, json: async () => ({ revision: "revision-2" }) };
  });
  assert.equal(response.revision, "revision-2");
  await assert.rejects(fetchSavedBag(token, async () => ({ ok: true, json: async () => ({ quantities: { 1: -1 } }) })));
});

test("missing profiles allow guest checkout and updates stay private", async () => {
  const token = "b".repeat(64);
  assert.equal(await fetchProfile(token, async () => ({ ok: false, status: 404, json: async () => ({ detail: "No saved details" }) })), null);
  const customer = { name: "Test Customer" };
  await saveProfile(token, customer, async (url, options) => {
    assert.equal(url, "/users/me");
    assert.equal(options.method, "PUT");
    assert.equal(options.headers.Authorization, `Bearer ${token}`);
    assert.deepEqual(JSON.parse(options.body), customer);
    return { ok: true, json: async () => ({ customer }) };
  });
});

test("payment and notification failures do not discard a saved order", async () => {
  const receipt = { id: "12345678-1234-4234-8234-123456789012", token: "c".repeat(64) };
  const updates = await fetchUpdates(receipt, async (url, options) => {
    assert.equal(options.headers.Authorization, `Bearer ${receipt.token}`);
    if (url.startsWith("/payments")) throw new Error("unavailable");
    return { ok: true, json: async () => ({ items: [{ id: "event-1", message: "Order confirmed" }] }) };
  });
  assert.equal(updates.unavailable, true);
  assert.equal(updates.events.length, 1);
  assert.equal(updates.payment, null);
});
