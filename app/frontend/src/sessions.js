import { apiRequest } from "./checkout.js";

export function getGuestToken(storage, crypto = globalThis.crypto) {
  try {
    const target = storage || globalThis.localStorage;
    const existing = target.getItem("shopstack-session");
    if (/^[a-f0-9]{64}$/.test(existing || "")) return existing;
    const token = Array.from(crypto.getRandomValues(new Uint8Array(32)), (value) => value.toString(16).padStart(2, "0")).join("");
    target.setItem("shopstack-session", token);
    return token;
  } catch { return null; }
}

const headers = (token) => ({ Authorization: `Bearer ${token}`, "Content-Type": "application/json" });

export async function fetchSavedBag(token, fetcher = fetch) {
  const bag = await apiRequest("/cart", { headers: headers(token) }, fetcher);
  if (!bag.quantities || typeof bag.quantities !== "object" || Array.isArray(bag.quantities) ||
      Object.entries(bag.quantities).some(([id, quantity]) => !/^[1-9][0-9]*$/.test(id) || !Number.isInteger(quantity) || quantity < 1 || quantity > 99)) {
    throw new Error("Invalid saved bag");
  }
  return bag;
}

export async function saveBag(token, cart, revision, fetcher = fetch) {
  const items = Object.entries(cart).map(([id, quantity]) => ({ product_id: Number(id), quantity }));
  return apiRequest("/cart", { method: "PUT", headers: headers(token), body: JSON.stringify({ items, revision }) }, fetcher);
}

export async function fetchProfile(token, fetcher = fetch) {
  try {
    const profile = await apiRequest("/users/me", { headers: headers(token) }, fetcher);
    if (!profile.customer || typeof profile.customer.name !== "string") throw new Error("Invalid delivery profile");
    return profile.customer;
  } catch (error) {
    if (error.status === 404) return null;
    throw error;
  }
}

export function saveProfile(token, customer, fetcher = fetch) {
  return apiRequest("/users/me", { method: "PUT", headers: headers(token), body: JSON.stringify(customer) }, fetcher);
}

export function forgetProfile(token, fetcher = fetch) {
  return apiRequest("/users/me", { method: "DELETE", headers: headers(token) }, fetcher);
}

export async function fetchUpdates(receipt, fetcher = fetch) {
  const results = await Promise.allSettled([
    apiRequest(`/payments/${receipt.id}`, { headers: headers(receipt.token) }, fetcher),
    apiRequest(`/notifications?order_id=${receipt.id}`, { headers: headers(receipt.token) }, fetcher),
  ]);
  return { payment: results[0].status === "fulfilled" ? results[0].value : null,
    events: results[1].status === "fulfilled" && Array.isArray(results[1].value.items) ? results[1].value.items : [],
    unavailable: results.some((result) => result.status === "rejected") };
}
