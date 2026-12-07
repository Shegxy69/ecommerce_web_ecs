import test from "node:test";
import assert from "node:assert/strict";
import { fetchProducts, filterProducts, formatPrice, readCart, reconcileCart, cartTotal } from "../src/shop.js";

const products = [
  { id: 1, name: "Headphones", category: "Audio", description: "Wireless music", price: 85000, currency: "NGN", image_url: "/products/images/wireless-headphones.svg", stock: 3 },
  { id: 2, name: "Keyboard", category: "Accessories", description: "Mechanical keys", price: 65000, currency: "NGN", image_url: "/products/images/mechanical-keyboard.svg", stock: 0 },
];

test("loads the public catalog from the same origin", async () => {
  const fetcher = async (url, options) => {
    assert.equal(url, "/products");
    assert.equal(options.headers.Accept, "application/json");
    return { ok: true, json: async () => ({ items: products }) };
  };
  assert.deepEqual(await fetchProducts(undefined, fetcher), products);
});

test("API failures and invalid product payloads show an error", async () => {
  await assert.rejects(fetchProducts(undefined, async () => ({ ok: false })));
  await assert.rejects(fetchProducts(undefined, async () => ({ ok: true, json: async () => ({}) })));
  await assert.rejects(fetchProducts(undefined, async () => ({ ok: true, json: async () => ({ items: [{ ...products[0], price: "bad" }] }) })));
});

test("search, category filtering, and sorting use live product data", () => {
  assert.equal(filterProducts(products, " WIRELESS ", "Audio", "featured")[0].id, 1);
  assert.equal(filterProducts(products, "wireless", "Accessories", "featured").length, 0);
  assert.deepEqual(filterProducts(products, "", "All products", "price-low").map((item) => item.id), [2, 1]);
  assert.deepEqual(products.map((item) => item.id), [1, 2]);
});

test("prices use naira and cart totals preserve kobo", () => {
  assert.match(formatPrice(1250000), /₦1,250,000\.00/);
  assert.equal(cartTotal([{ price: 0.1, quantity: 3 }, { price: 0.2, quantity: 1 }]), 0.5);
});

test("restored bags reject invalid quantities, clamp stock, and remove missing products", () => {
  assert.deepEqual(reconcileCart({ 1: 50, 2: 3, 999: 1 }, products), { 1: 3 });
  assert.deepEqual(reconcileCart({ 1: -1 }, products), {});
  assert.deepEqual(reconcileCart({ 1: "2" }, products), {});
  assert.deepEqual(readCart({ getItem: () => "broken" }), {});
  assert.deepEqual(readCart({ getItem: () => "null" }), {});
  assert.deepEqual(readCart({ getItem: () => { throw new Error("disabled"); } }), {});
});
