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
const built = buildSync({ entryPoints: ["src/Bag.jsx"], bundle: true, platform: "node", format: "esm", packages: "external", write: false });
const directory = mkdtempSync(join(tmpdir(), "shopstack-bag-test-"));
const modulePath = join(directory, "Bag.mjs");
writeFileSync(modulePath, built.outputFiles[0].text.replaceAll('from "react"', `from "${pathToFileURL(require.resolve("react")).href}"`));
const { default: Bag } = await import(pathToFileURL(modulePath).href);
const { act } = Renderer;

const product = { id: 1, name: "Headphones", price: 85000, currency: "NGN", stock: 3, quantity: 2, image_url: "/image.svg" };
const quote = { currency: "NGN", payment_method: "pay_on_delivery", items: [
  { product_id: 1, name: "Headphones", quantity: 2, unit_price_kobo: 8500000, line_total_kobo: 17000000 },
], subtotal_kobo: 17000000, delivery_fee_kobo: 0, total_kobo: 17000000 };
const customer = { name: "Test Customer", email: "customer@example.test", phone: "+2348000000000", address: "10 Test Street", city: "Ikeja", state: "Lagos", country: "Nigeria" };
const order = { ...quote, customer, id: "12345678-1234-4234-8234-123456789012", reference: "SS-TEST", status: "confirmed", payment_status: "due_on_delivery" };
function storage() {
  const values = new Map();
  return { getItem: (key) => values.get(key) || null, setItem: (key, value) => values.set(key, value), removeItem: (key) => values.delete(key) };
}
function text(node) { return typeof node === "string" || typeof node === "number" ? String(node) : node.children.map(text).join(""); }
function button(view, label) { return view.root.findAllByType("button").find((node) => text(node) === label); }

async function setup(fetcher, extraProps = {}) {
  const originals = { fetch: globalThis.fetch, sessionStorage: globalThis.sessionStorage, localStorage: globalThis.localStorage };
  globalThis.fetch = fetcher;
  globalThis.sessionStorage = storage();
  globalThis.localStorage = storage();
  const placed = [];
  let view;
  await act(async () => { view = Renderer.create(React.createElement(Bag, {
    dialog: React.createRef(), items: [product], count: 2, onQuantity: () => {}, onPlaced: (value) => placed.push(value), ...extraProps,
  }), { createNodeMock: () => ({ close() {} }) }); });
  return { view, placed, cleanup: () => { act(() => view.unmount()); Object.assign(globalThis, originals); } };
}

async function fillCheckout(view) {
  await act(async () => { button(view, "Continue to checkout").props.onClick(); });
  await act(async () => {
    for (const input of view.root.findAllByType("input")) {
      if (customer[input.props.name]) input.props.onChange({ target: { value: customer[input.props.name] } });
    }
  });
}

test("bag progresses through delivery details to an unpaid order confirmation", async () => {
  const state = await setup(async (url, options) => ({ ok: true, json: async () => url === "/orders/quote" ? quote : { order } }));
  try {
    await fillCheckout(state.view);
    assert.ok(button(state.view, "Place order · Pay on delivery"));
    await act(async () => { await state.view.root.findByType("form").props.onSubmit({ preventDefault() {} }); });
    assert.equal(state.placed.length, 1);
    assert.match(text(state.view.root), /Order confirmed/);
    assert.match(text(state.view.root), /Payment due on delivery/);
    assert.equal(globalThis.sessionStorage.getItem("shopstack-checkout"), null);
  } finally { state.cleanup(); }
});

test("a lost response keeps the same order key when the shopper retries", async () => {
  const keys = [];
  const state = await setup(async (url, options) => {
    if (url === "/orders/quote") return { ok: true, json: async () => quote };
    keys.push(options.headers["Idempotency-Key"]);
    if (keys.length === 1) throw new Error("response lost");
    return { ok: true, json: async () => ({ order, created: false }) };
  });
  try {
    await fillCheckout(state.view);
    await act(async () => { await state.view.root.findByType("form").props.onSubmit({ preventDefault() {} }); });
    assert.ok(button(state.view, "Retry order"));
    assert.ok(globalThis.sessionStorage.getItem("shopstack-checkout"));
    await act(async () => { await state.view.root.findByType("form").props.onSubmit({ preventDefault() {} }); });
    assert.equal(keys[0], keys[1]);
    assert.equal(state.placed.length, 1);
  } finally { state.cleanup(); }
});

test("a changed price asks the shopper to review before creating another attempt", async () => {
  const state = await setup(async (url) => url === "/orders/quote" ? { ok: true, json: async () => quote } :
    { ok: false, status: 409, json: async () => ({ detail: "Prices have changed. Review the updated total." }) });
  try {
    await fillCheckout(state.view);
    await act(async () => { await state.view.root.findByType("form").props.onSubmit({ preventDefault() {} }); });
    assert.equal(state.placed.length, 0);
    assert.match(text(state.view.root), /Prices have changed/);
    assert.ok(button(state.view, "Check prices and availability"));
    assert.equal(globalThis.sessionStorage.getItem("shopstack-checkout"), null);
  } finally { state.cleanup(); }
});

test("saved delivery details autofill and order updates reflect collected cash", async () => {
  const requests = [];
  const state = await setup(async (url, options) => {
    requests.push({ url, ...options });
    let value;
    if (url === "/users/me") value = { customer };
    else if (url === "/orders/quote") value = quote;
    else if (url === "/orders/checkout") value = { order };
    else if (url.startsWith("/payments")) value = { status: "paid" };
    else value = { items: [{ id: "event-1", message: "Your order is confirmed.", created_at: "2026-12-11T12:00:00Z" }] };
    return { ok: true, json: async () => value };
  }, { guestToken: "c".repeat(64), cartStatus: "saved" });
  try {
    await act(async () => { button(state.view, "Continue to checkout").props.onClick(); });
    assert.equal(state.view.root.findByProps({ name: "name" }).props.value, customer.name);
    assert.equal(state.view.root.findByProps({ type: "checkbox" }).props.checked, true);
    await act(async () => { await state.view.root.findByType("form").props.onSubmit({ preventDefault() {} }); });
    assert.ok(requests.some((request) => request.url === "/users/me" && request.method === "PUT"));
    assert.match(text(state.view.root), /Payment received on delivery/);
    assert.match(text(state.view.root), /Your order is confirmed/);
    const checkout = requests.find((request) => request.url === "/orders/checkout");
    assert.equal(JSON.parse(checkout.body).cart_token, "c".repeat(64));
    assert.equal(state.placed.length, 1);
  } finally { state.cleanup(); }
});
