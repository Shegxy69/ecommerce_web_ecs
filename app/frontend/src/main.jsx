import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { fetchProducts, filterProducts, formatPrice, readCart, reconcileCart, cartTotal } from "./shop.js";
import "./style.css";

function App() {
  const [products, setProducts] = useState([]);
  const [status, setStatus] = useState("loading");
  const [attempt, setAttempt] = useState(0);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("All products");
  const [sort, setSort] = useState("featured");
  const [cart, setCart] = useState(() => readCart());
  const [notice, setNotice] = useState("");
  const dialog = useRef(null);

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
    setCart((current) => {
      const next = { ...current, [product.id]: Math.max(0, Math.min(product.stock, (current[product.id] || 0) + change)) };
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
        <div className="benefits"><span>✦ Curated everyday essentials</span><span>₦ All prices in Nigerian naira</span><span>↗ A better-equipped everyday</span></div>
        <section className="catalog" id="products" aria-labelledby="catalog-heading" aria-busy={status === "loading"}>
          <div className="section-heading"><div><p className="eyebrow">FIND YOUR NEXT FAVOURITE</p><h2 id="catalog-heading">The collection<span>.</span></h2></div><p>{status === "ready" ? `${products.length} essentials, endless possibilities` : "Everyday upgrades start here"}</p></div>
          <div className="toolbar"><label className="search"><span aria-hidden="true">⌕</span><span className="sr-only">Search products</span><input type="search" placeholder="Search the collection…" value={search} onChange={(event) => setSearch(event.target.value)} /></label><label className="sort">Sort by <select value={sort} onChange={(event) => setSort(event.target.value)}><option value="featured">Featured</option><option value="price-low">Price: low to high</option><option value="price-high">Price: high to low</option><option value="name">Name: A–Z</option></select></label></div>
          <div className="categories" aria-label="Product categories">{categories.map((name) => <button key={name} aria-pressed={category === name} className={category === name ? "selected" : ""} onClick={() => setCategory(name)}>{name}</button>)}</div>
          {status === "loading" && <p className="state" role="status">Getting the collection ready…</p>}
          {status === "error" && <div className="state" role="alert"><h3>The collection is taking a moment.</h3><p>We couldn’t load the products. Please try again.</p><button className="primary-button" onClick={() => setAttempt((value) => value + 1)}>Try again</button></div>}
          {status === "ready" && <><p className="results" aria-live="polite">Showing {visible.length} of {products.length} products</p><div className="cards">{visible.map((product) => (
            <article className="product" key={product.id}>
              <div className="product-image"><img src={product.image_url} alt={product.name} loading="lazy" width="480" height="360" onError={(event) => { event.currentTarget.onerror = null; event.currentTarget.src = "/products/images/fallback.svg"; }} /><span className="product-category">{product.category}</span></div>
              <div className="product-info"><h3>{product.name}</h3><p className="description">{product.description}</p><div className="product-bottom"><strong>{formatPrice(product.price, product.currency)}</strong><button className="add-button" aria-label={`Add ${product.name} to bag`} disabled={product.stock === 0 || (cart[product.id] || 0) >= product.stock} onClick={() => { changeQuantity(product, 1); setNotice(`${product.name} added to your bag`); }}>{product.stock === 0 ? "Sold out" : (cart[product.id] || 0) >= product.stock ? "At limit" : <>Add <span aria-hidden="true">+</span></>}</button></div></div>
            </article>
          ))}</div>{visible.length === 0 && <div className="state"><h3>No matches just yet.</h3><p>Try a different search or category.</p><button onClick={() => { setSearch(""); setCategory("All products"); }}>View all products</button></div>}</>}
        </section>
        <section className="closing"><p className="eyebrow">SMALL UPGRADES. BIG DIFFERENCE.</p><h2>Your everyday, a little better.</h2><p>Discover the essentials that fit right into your life.</p></section>
      </main>
      <footer className="page"><span className="brand">ShopStack.</span><span>A curated sample store · Prices in NGN</span></footer>
      <p className="sr-only" role="status" aria-live="polite">{notice}</p>
      <dialog ref={dialog} className="bag" aria-labelledby="bag-heading"><div className="bag-heading"><h2 id="bag-heading">Your bag <span>({count})</span></h2><button autoFocus onClick={() => dialog.current.close()} aria-label="Close bag">✕</button></div><p className="bag-note">Saved on this device. Checkout is not available in this sample store.</p>{cartItems.length === 0 ? <p className="state">Your next favourite is waiting. Explore the collection to fill your bag.</p> : <><ul className="bag-items">{cartItems.map((product) => <li key={product.id}><img src={product.image_url} alt="" width="80" height="60" /><div><h3>{product.name}</h3><p>{formatPrice(product.price, product.currency)}</p><div className="quantity"><button aria-label={`Remove one ${product.name}`} onClick={() => changeQuantity(product, -1)}>−</button><span>{product.quantity}</span><button aria-label={`Add one ${product.name}`} disabled={product.quantity >= product.stock} onClick={() => changeQuantity(product, 1)}>+</button></div></div></li>)}</ul><div className="bag-total"><span>Subtotal</span><strong>{formatPrice(cartTotal(cartItems))}</strong></div></>}<button className="primary-button continue-button" onClick={() => dialog.current.close()}>Continue exploring</button></dialog>
    </>
  );
}

createRoot(document.getElementById("root")).render(<App />);
