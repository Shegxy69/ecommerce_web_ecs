import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import Renderer from "react-test-renderer";
import { buildSync } from "esbuild";
import { createRequire } from "node:module";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const built = buildSync({ entryPoints: ["src/main.jsx"], bundle: true, platform: "node", format: "esm", packages: "external", loader: { ".css": "empty" }, write: false });
const directory = mkdtempSync(join(tmpdir(), "shopstack-app-test-"));
const modulePath = join(directory, "App.mjs");
let source = built.outputFiles[0].text;
for (const name of ["react", "react-dom/client"]) source = source.replaceAll(`from "${name}"`, `from "${pathToFileURL(require.resolve(name)).href}"`);
writeFileSync(modulePath, source);
const { App } = await import(pathToFileURL(modulePath).href);
const { act } = Renderer;
const product = { id: 1, name: "Headphones", category: "Audio", description: "Wireless audio", price: 85000, currency: "NGN", stock: 3, image_url: "/image.svg" };

async function checkHydration(localBag, remoteBag, expected) {
  const original = { fetch: globalThis.fetch, localStorage: globalThis.localStorage, sessionStorage: globalThis.sessionStorage };
  const values = new Map([["shopstack-cart", JSON.stringify(localBag)], ["shopstack-session", "a".repeat(64)]]);
  globalThis.localStorage = { getItem: (key) => values.get(key) || null, setItem: (key, value) => values.set(key, value) };
  globalThis.sessionStorage = { getItem: () => null };
  const saves = [];
  globalThis.fetch = async (url, options) => {
    if (url === "/products") return { ok: true, json: async () => ({ items: [product] }) };
    if (url === "/users/me") return { ok: false, status: 404, json: async () => ({ detail: "No saved profile" }) };
    if (options.method === "PUT") {
      saves.push(JSON.parse(options.body));
      return { ok: true, json: async () => ({ revision: "next" }) };
    }
    return { ok: true, json: async () => remoteBag };
  };
  let view;
  try {
    await act(async () => { view = Renderer.create(React.createElement(App), { createNodeMock: () => ({ open: false, close() {}, showModal() {} }) }); });
    const badge = view.root.findAllByType("button").find((button) => button.props.className === "cart-button");
    assert.equal(badge.findByType("span").children[0], String(expected));
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 450)); });
    assert.ok(saves.length);
    assert.deepEqual(saves.at(-1).items, expected ? [{ product_id: 1, quantity: expected }] : []);
    assert.equal(saves[0].revision, remoteBag.revision);
  } finally {
    if (view) act(() => view.unmount());
    Object.assign(globalThis, original);
  }
}

test("an authoritative empty bag prevents old local items returning after checkout", async () => {
  await checkHydration({ 1: 2 }, { quantities: {}, revision: "checked-out" }, 0);
});

test("the storefront restores a private saved bag before syncing changes", async () => {
  await checkHydration({}, { quantities: { 1: 2 }, revision: "saved" }, 2);
});
