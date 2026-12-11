import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { fetchProducts, filterProducts, formatPrice, readCart, reconcileCart } from "./shop.js";
import Bag from "./Bag.jsx";
import { fetchSavedBag, getGuestToken, saveBag } from "./sessions.js";
import "./style.css";

export function App() {
  const [products, setProducts] = useState([]);
  const [status, setStatus] = useState("loading");
  const [attempt, setAttempt] = useState(0);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("All products");
  const [sort, setSort] = useState("featured");
  const [cart, setCart] = useState(() => readCart());
  const [notice, setNotice] = useState("");
  const dialog = useRef(null);
  const appliedOrders = useRef(new Set());
  const [guestToken] = useState(() => getGuestToken());
  const [cartLoaded, setCartLoaded] = useState(false);
  const [cartStatus, setCartStatus] = useState("loading");
  const cartRevision = useRef(null);
  const cartQueue = useRef(Promise.resolve());
  const cartEpoch = useRef(0);
  const cartTouched = useRef(false);
  const [selectedProduct, setSelectedProduct] = useState(null);
  const detailDialog = useRef(null);

  useEffect(() => {
    if (!guestToken) { setCartLoaded(true); setCartStatus("local"); return; }
    let active = true;
    fetchSavedBag(guestToken).then((saved) => {
      if (!active) return;
      cartRevision.current = saved.revision;
      setCart((current) => cartTouched.current || saved.revision === null ? current : saved.quantities);
      setCartStatus("saved"); setCartLoaded(true);
    }).catch(() => { if (active) { setCartStatus("local"); setCartLoaded(true); } });
    return () => { active = false; };
  }, [guestToken]);

  useEffect(() => {
    if (!cartLoaded || !guestToken || status !== "ready") return;
    let active = true;
    const epoch = cartEpoch.current;
    const timer = setTimeout(() => {
      cartQueue.current = cartQueue.current.then(async () => {
        if (epoch !== cartEpoch.current) return;
        if (active) setCartStatus("saving");
        try {
          const saved = await saveBag(guestToken, cart, cartRevision.current);
          cartRevision.current = saved.revision;
          if (active) setCartStatus("saved");
        } catch (failure) {
          if (failure.status === 409) {
            try {
              const latest = await fetchSavedBag(guestToken);
              cartRevision.current = latest.revision;
              if (active && epoch === cartEpoch.current) { setCart(reconcileCart(latest.quantities, products)); setCartStatus("updated"); }
            } catch { if (active) setCartStatus("local"); }
          } else if (active) setCartStatus("local");
        }
      });
    }, 350);
    return () => { active = false; clearTimeout(timer); };
  }, [cart, cartLoaded, guestToken, products, status]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 5000);
    return () => clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (selectedProduct && !detailDialog.current.open) detailDialog.current.showModal();
  }, [selectedProduct]);

  useEffect(() => {
    const controller = new AbortController();
    setStatus("loading");
    fetchProducts(controller.signal).then((items) => {
      setProducts(items);
      setCart((current) => reconcileCart(current, items));
      setStatus("ready");
    }).catch((error) => {
      if (error.name !== "AbortError") setStatus("error");
    });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => {
    try { localStorage.setItem("shopstack-cart", JSON.stringify(cart)); } catch { /* Browsing still works without storage. */ }
  }, [cart]);

  const categories = ["All products", ...new Set(products.map((product) => product.category))];
  const visible = useMemo(() => filterProducts(products, search, category, sort), [products, search, category, sort]);
  const cartItems = products.filter((product) => cart[product.id]).map((product) => ({ ...product, quantity: cart[product.id] }));
  const count = cartItems.reduce((total, product) => total + product.quantity, 0);

  function changeQuantity(product, change) {
    cartTouched.current = true;
    setCart((current) => {
      const next = { ...current, [product.id]: Math.max(0, Math.min(99, product.stock, (current[product.id] || 0) + change)) };
      return reconcileCart(next, products);
    });
  }

  return (
    <>
      <a className="skip-link" href="#products">Skip to products</a>
      <div className="topline">Everyday essentials. Thoughtfully selected.</div>
      <header className="header page">
        <a className="brand" href="/" aria-label="ShopStack home"><span className="brand-icon">S</span> ShopStack<span className="brand-dot">.</span></a>
        <a className="browse-link" href="#products">Explore the collection ↗</a>
        <button className="cart-button" onClick={() => dialog.current.showModal()} disabled={status !== "ready"}>Your bag <span>{count}</span></button>
      </header>
      <main className="page">
        <section className="hero">
          <div className="hero-copy"><p className="eyebrow">THE EVERYDAY COLLECTION</p><h1>Good tech.<br />Great everyday.</h1><p>Find your next favourite for work, play, and all the moments in between.</p><a className="primary-link" href="#products">Find your everyday ↗</a></div>
          <div className="hero-art" aria-hidden="true"><div className="hero-orbit" /><span className="hero-tag">Made for your day</span><img src="/products/images/wireless-headphones.svg" alt="" /><span className="hero-caption">A little upgrade.<br />A lot to love.</span></div>
        </section>
        <div className="benefits"><span>✦ Curated everyday essentials</span><span>₦ All prices in Nigerian naira</span><span>✓ Pay on delivery</span></div>
        <section className="catalog" id="products" aria-labelledby="catalog-heading" aria-busy={status === "loading"}>
          <div className="section-heading"><div><p className="eyebrow">FIND YOUR NEXT FAVOURITE</p><h2 id="catalog-heading">The collection<span>.</span></h2></div><p>{status === "ready" ? `${products.length} essentials, endless possibilities` : "Everyday upgrades start here"}</p></div>
          <div className="toolbar"><label className="search"><span aria-hidden="true">⌕</span><span className="sr-only">Search products</span><input type="search" placeholder="Search the collection…" value={search} onChange={(event) => setSearch(event.target.value)} /></label><label className="sort">Sort by <select value={sort} onChange={(event) => setSort(event.target.value)}><option value="featured">Featured</option><option value="price-low">Price: low to high</option><option value="price-high">Price: high to low</option><option value="name">Name: A–Z</option></select></label></div>
          <div className="categories" aria-label="Product categories">{categories.map((name) => <button key={name} aria-pressed={category === name} className={category === name ? "selected" : ""} onClick={() => setCategory(name)}>{name}<span className="category-count">{name === "All products" ? products.length : products.filter((item) => item.category === name).length}</span></button>)}</div>
          {status === "loading" && <p className="state" role="status">Getting the collection ready…</p>}
          {status === "error" && <div className="state" role="alert"><h3>The collection is taking a moment.</h3><p>We couldn’t load the products. Please try again.</p><button className="primary-button" onClick={() => setAttempt((value) => value + 1)}>Try again</button></div>}
          {status === "ready" && <><p className="results" aria-live="polite">Showing {visible.length} of {products.length} products</p><div className="cards">{visible.map((product) => (
            <article className="product" key={product.id}>
              <div className="product-image"><button className="view-product" aria-label={`View ${product.name} details`} onClick={() => setSelectedProduct(product)}><img src={product.image_url} alt={product.name} loading="lazy" width="480" height="360" onError={(event) => { event.currentTarget.onerror = null; event.currentTarget.src = "/products/images/fallback.svg"; }} /></button><span className="product-category">{product.category}</span><span className={`stock-badge ${product.stock <= 5 ? "low-stock" : ""}`}>{!product.stock ? "Sold out" : product.stock <= 5 ? `Only ${product.stock} left` : "In stock"}</span></div>
              <div className="product-info"><h3><button className="product-name" onClick={() => setSelectedProduct(product)}>{product.name}</button></h3><p className="description">{product.description}</p><div className="product-bottom"><strong>{formatPrice(product.price, product.currency)}</strong><button className="add-button" aria-label={`Add ${product.name} to bag`} disabled={product.stock === 0 || (cart[product.id] || 0) >= Math.min(99, product.stock)} onClick={() => { changeQuantity(product, 1); setNotice(`${product.name} added to your bag`); }}>{product.stock === 0 ? "Sold out" : (cart[product.id] || 0) >= Math.min(99, product.stock) ? "At limit" : <>Add <span aria-hidden="true">+</span></>}</button></div></div>
            </article>
          ))}</div>{visible.length === 0 && <div className="state"><h3>No matches just yet.</h3><p>Try a different search or category.</p><button onClick={() => { setSearch(""); setCategory("All products"); }}>View all products</button></div>}</>}
        </section>
        <section className="closing"><p className="eyebrow">SMALL UPGRADES. BIG DIFFERENCE.</p><h2>Your everyday, a little better.</h2><p>Discover the essentials that fit right into your life.</p></section>
      </main>
      <footer className="page"><span className="brand">ShopStack.</span><span>A curated sample store · Prices in NGN</span></footer>
      {notice && <div className="shopping-toast" role="status"><span>✓ {notice}</span><button aria-label="Dismiss message" onClick={() => setNotice("")}>×</button></div>}
      <Bag dialog={dialog} items={cartItems} count={count} guestToken={guestToken} cartStatus={cartStatus} onQuantity={changeQuantity} onPlaced={(order) => {
        if (appliedOrders.current.has(order.id)) return;
        appliedOrders.current.add(order.id);
        cartTouched.current = true;
        cartEpoch.current += 1;
        setCart((current) => {
          const next = { ...current };
          for (const item of order.items) {
            const remaining = Math.max(0, (next[item.product_id] || 0) - item.quantity);
            if (remaining) next[item.product_id] = remaining;
            else delete next[item.product_id];
          }
          return next;
        });
        setAttempt((value) => value + 1);
      }} />
      <dialog className="product-detail" ref={detailDialog} aria-labelledby="detail-heading" onClose={() => setSelectedProduct(null)}>
        {selectedProduct && <><button className="detail-close" aria-label="Close product details" onClick={() => detailDialog.current.close()}>×</button>
          <img src={selectedProduct.image_url} alt={selectedProduct.name} width="480" height="360" />
          <div className="detail-copy"><p className="eyebrow">{selectedProduct.category}</p><h2 id="detail-heading">{selectedProduct.name}</h2><p>{selectedProduct.description}</p>
          <p className="detail-stock">{selectedProduct.stock ? `${selectedProduct.stock} available · Pay on delivery` : "Currently sold out"}</p><strong>{formatPrice(selectedProduct.price)}</strong>
          <button className="primary-button continue-button" disabled={!selectedProduct.stock || (cart[selectedProduct.id] || 0) >= Math.min(99, selectedProduct.stock)} onClick={() => {
            changeQuantity(selectedProduct, 1); setNotice(`${selectedProduct.name} added to your bag`); detailDialog.current.close();
          }}>Add to bag</button></div></>}
      </dialog>
    </>
  );
}

if (typeof document !== "undefined") createRoot(document.getElementById("root")).render(<App />);
