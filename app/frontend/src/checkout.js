const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const TOKEN = /^[0-9a-f]{64}$/;

export class CheckoutError extends Error {
  constructor(message, status = 0) { super(message); this.status = status; }
}

export async function apiRequest(url, options, fetcher = fetch) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetcher(url, { ...options, signal: controller.signal, cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new CheckoutError(
      typeof data.detail === "string" ? data.detail : "Please check your delivery details and try again.", response.status);
    return data;
  } finally { clearTimeout(timeout); }
}

export function validQuote(quote) {
  return quote?.currency === "NGN" && quote.payment_method === "pay_on_delivery" &&
    Array.isArray(quote.items) && quote.items.length > 0 && quote.items.every((item) =>
      Number.isSafeInteger(item.product_id) && item.product_id > 0 &&
      Number.isInteger(item.quantity) && item.quantity > 0 && item.quantity <= 99 && typeof item.name === "string" &&
      Number.isSafeInteger(item.unit_price_kobo) && item.unit_price_kobo > 0 &&
      item.line_total_kobo === item.unit_price_kobo * item.quantity) &&
    Number.isSafeInteger(quote.subtotal_kobo) && Number.isSafeInteger(quote.delivery_fee_kobo) && quote.delivery_fee_kobo >= 0 &&
    quote.subtotal_kobo === quote.items.reduce((total, item) => total + item.line_total_kobo, 0) &&
    Number.isSafeInteger(quote.total_kobo) && quote.total_kobo === quote.subtotal_kobo + quote.delivery_fee_kobo;
}

export async function fetchQuote(items, fetcher = fetch) {
  const quote = await apiRequest("/orders/quote", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ items: items.map((item) => ({ product_id: item.id, quantity: item.quantity })) }),
  }, fetcher);
  if (!validQuote(quote)) throw new CheckoutError("We couldn’t confirm the checkout total. Please try again.");
  return quote;
}

export function createAttempt(quote, customer, crypto = globalThis.crypto) {
  if (!validQuote(quote)) throw new CheckoutError("Please refresh the checkout total.");
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
  const key = `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  const accessToken = Array.from(crypto.getRandomValues(new Uint8Array(32)), (value) => value.toString(16).padStart(2, "0")).join("");
  return { key, quote, payload: { items: quote.items.map(({ product_id, quantity }) => ({ product_id, quantity })),
    customer, payment_method: "pay_on_delivery", expected_total_kobo: quote.total_kobo, access_token: accessToken } };
}

export function readPending(storage) {
  try {
    const attempt = JSON.parse((storage || globalThis.sessionStorage).getItem("shopstack-checkout"));
    if (UUID.test(attempt?.key) && TOKEN.test(attempt?.payload?.access_token) && validQuote(attempt.quote) &&
        attempt.payload.expected_total_kobo === attempt.quote.total_kobo && attempt.payload.customer &&
        JSON.stringify(attempt.payload.items) === JSON.stringify(attempt.quote.items.map(({ product_id, quantity }) => ({ product_id, quantity })))) return attempt;
  } catch { /* A fresh checkout remains available if session storage is empty. */ }
  return null;
}

export function savePending(attempt, storage = globalThis.sessionStorage) {
  storage.setItem("shopstack-checkout", JSON.stringify(attempt));
}

export function clearPending(storage = globalThis.sessionStorage) {
  storage.removeItem("shopstack-checkout");
}

export function readReceipt(storage) {
  try {
    const receipt = JSON.parse((storage || globalThis.sessionStorage).getItem("shopstack-order"));
    if (UUID.test(receipt?.id) && TOKEN.test(receipt?.token)) return receipt;
  } catch { /* No receipt saved in this tab. */ }
  return null;
}

export function saveReceipt(order, attempt, storage = globalThis.sessionStorage) {
  storage.setItem("shopstack-order", JSON.stringify({ id: order.id, token: attempt.payload.access_token }));
  clearPending(storage);
}

export async function submitOrder(attempt, fetcher = fetch) {
  const data = await apiRequest("/orders/checkout", { method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": attempt.key }, body: JSON.stringify(attempt.payload),
  }, fetcher);
  const order = data.order;
  if (!validQuote(order) || !UUID.test(order.id) || !["due_on_delivery", "paid"].includes(order.payment_status) || order.status !== "confirmed") {
    throw new CheckoutError("We couldn’t confirm the result. Retry this order to check its status safely.");
  }
  return order;
}

export async function fetchReceipt(receipt, fetcher = fetch) {
  const data = await apiRequest(`/orders/${receipt.id}`, { headers: { Authorization: `Bearer ${receipt.token}` } }, fetcher);
  if (!validQuote(data.order)) throw new CheckoutError("We couldn’t retrieve your order. Please try again.");
  return data.order;
}
