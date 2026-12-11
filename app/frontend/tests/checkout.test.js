import test from "node:test";
import assert from "node:assert/strict";
import { CheckoutError, createAttempt, fetchQuote, fetchReceipt, readPending, readReceipt, savePending, saveReceipt, submitOrder, validQuote } from "../src/checkout.js";

const quote = { currency: "NGN", payment_method: "pay_on_delivery", items: [
  { product_id: 1, name: "Headphones", quantity: 2, unit_price_kobo: 8500000, line_total_kobo: 17000000 },
], subtotal_kobo: 17000000, delivery_fee_kobo: 250000, total_kobo: 17250000 };
const customer = { name: "Test Customer", email: "customer@example.test", phone: "+2348000000000", address: "10 Test Street", city: "Ikeja", state: "Lagos", country: "Nigeria" };
const order = { ...quote, id: "12345678-1234-4234-8234-123456789012", reference: "SS-12345678123442348234123456789012", customer, status: "confirmed", payment_status: "due_on_delivery" };
function storage() {
  const values = new Map();
  return { getItem: (key) => values.get(key) || null, setItem: (key, value) => values.set(key, value), removeItem: (key) => values.delete(key) };
}

test("checkout gets trusted totals from the order API using product IDs and quantities", async () => {
  const result = await fetchQuote([{ id: 1, quantity: 2, price: 1 }], async (url, options) => {
    assert.equal(url, "/orders/quote");
    assert.deepEqual(JSON.parse(options.body), { items: [{ product_id: 1, quantity: 2 }] });
    assert.equal(options.cache, "no-store");
    return { ok: true, json: async () => quote };
  });
  assert.deepEqual(result, quote);
  assert.equal(validQuote({ ...quote, total_kobo: 1 }), false);
});

test("safe retries preserve the checkout key, delivery details, token, and reviewed total", async () => {
  const attempt = createAttempt(quote, customer);
  const saved = storage();
  savePending(attempt, saved);
  const restored = readPending(saved);
  assert.deepEqual(restored, attempt);
  assert.match(attempt.payload.access_token, /^[a-f0-9]{64}$/);
  const fetcher = async (url, options) => {
    assert.equal(url, "/orders/checkout");
    assert.equal(options.headers["Idempotency-Key"], attempt.key);
    assert.equal(JSON.parse(options.body).expected_total_kobo, 17250000);
    return { ok: true, json: async () => ({ order, created: false }) };
  };
  assert.deepEqual(await submitOrder(restored, fetcher), order);
  saveReceipt(order, restored, saved);
  assert.equal(readPending(saved), null);
  assert.deepEqual(readReceipt(saved), { id: order.id, token: attempt.payload.access_token });
  assert.equal(saved.getItem("shopstack-order").includes(customer.address), false);
});

test("failed requests keep the pending attempt available for recovery", async () => {
  const saved = storage();
  const attempt = createAttempt(quote, customer);
  savePending(attempt, saved);
  await assert.rejects(submitOrder(attempt, async () => { throw new Error("connection lost"); }));
  assert.deepEqual(readPending(saved), attempt);
  await assert.rejects(submitOrder(attempt, async () => ({ ok: false, status: 409, json: async () => ({ detail: "Stock changed" }) })),
    (error) => error instanceof CheckoutError && error.status === 409);
});

test("order retrieval uses a bearer token and never puts it in the URL", async () => {
  const receipt = { id: order.id, token: "a".repeat(64) };
  assert.deepEqual(await fetchReceipt(receipt, async (url, options) => {
    assert.equal(url, `/orders/${order.id}`);
    assert.equal(options.headers.Authorization, `Bearer ${receipt.token}`);
    return { ok: true, json: async () => ({ order }) };
  }), order);
});

test("invalid storage or quotes cannot start checkout", () => {
  assert.equal(readPending({ getItem: () => "broken" }), null);
  assert.equal(readPending({ getItem: () => "{}" }), null);
  assert.equal(readReceipt({ getItem: () => "null" }), null);
  assert.throws(() => createAttempt({ ...quote, currency: "USD" }, customer));
  assert.throws(() => savePending(createAttempt(quote, customer), { setItem: () => { throw new Error("disabled"); } }));
});
