export function formatPrice(price, currency = "NGN") {
  return new Intl.NumberFormat("en-NG", { style: "currency", currency, minimumFractionDigits: 2 }).format(price);
}

export async function fetchProducts(signal, fetcher = fetch) {
  const response = await fetcher("/products", { signal, cache: "no-store", headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error("Products unavailable");
  const data = await response.json();
  if (!Array.isArray(data.items) || data.items.some((item) =>
    !Number.isInteger(item.id) || typeof item.name !== "string" || typeof item.category !== "string" ||
    typeof item.description !== "string" || typeof item.image_url !== "string" ||
    !Number.isFinite(item.price) || item.price <= 0 || item.currency !== "NGN" ||
    !Number.isInteger(item.stock) || item.stock < 0
  )) throw new Error("Invalid product catalog");
  return data.items;
}

export function filterProducts(products, search, category, sort) {
  const query = search.trim().toLowerCase();
  const items = products.filter((product) => (category === "All products" || product.category === category) &&
    `${product.name} ${product.description} ${product.category}`.toLowerCase().includes(query));
  if (sort === "price-low") items.sort((a, b) => a.price - b.price);
  if (sort === "price-high") items.sort((a, b) => b.price - a.price);
  if (sort === "name") items.sort((a, b) => a.name.localeCompare(b.name));
  return items;
}

export function readCart(storage) {
  try {
    const value = JSON.parse((storage || globalThis.localStorage).getItem("shopstack-cart") || "{}");
    return value && typeof value === "object" && !Array.isArray(value) ? value : {};
  } catch { return {}; }
}

export function reconcileCart(cart, products) {
  return Object.fromEntries(products.filter((product) => Number.isInteger(cart[product.id]) && cart[product.id] > 0 && product.stock > 0)
    .map((product) => [product.id, Math.min(99, cart[product.id], product.stock)]));
}

export function cartTotal(items) {
  return items.reduce((total, item) => total + Math.round(item.price * 100) * item.quantity, 0) / 100;
}
