import React, { useEffect, useRef, useState } from "react";
import { cartTotal, formatPrice } from "./shop.js";
import { CheckoutError, clearPending, createAttempt, fetchQuote, fetchReceipt, readPending, readReceipt, savePending, saveReceipt, submitOrder } from "./checkout.js";
import { fetchProfile, fetchUpdates, forgetProfile, saveProfile } from "./sessions.js";

const fields = [
  { name: "name", label: "Full name", autoComplete: "name", minLength: 2, maxLength: 100 },
  { name: "email", label: "Email address", type: "email", autoComplete: "email", maxLength: 254 },
  { name: "phone", label: "Phone number", type: "tel", autoComplete: "tel", minLength: 7, maxLength: 25 },
  { name: "address", label: "Delivery address", autoComplete: "street-address", minLength: 5, maxLength: 250 },
  { name: "city", label: "City", autoComplete: "address-level2", minLength: 2, maxLength: 80 },
  { name: "state", label: "State", autoComplete: "address-level1", minLength: 2, maxLength: 80 },
];

function Totals({ quote, paid = false }) {
  return <dl className="checkout-totals"><div><dt>Subtotal</dt><dd>{formatPrice(quote.subtotal_kobo / 100)}</dd></div>
    <div><dt>Delivery</dt><dd>{quote.delivery_fee_kobo ? formatPrice(quote.delivery_fee_kobo / 100) : "Free"}</dd></div>
    <div className="checkout-total"><dt>{paid ? "Total paid" : "Due on delivery"}</dt><dd>{formatPrice(quote.total_kobo / 100)}</dd></div></dl>;
}

export default function Bag({ dialog, items, count, guestToken, cartStatus = "local", onQuantity, onPlaced }) {
  const pending = useRef(readPending());
  const submitting = useRef(false);
  const [stage, setStage] = useState(pending.current ? "checkout" : "bag");
  const [quote, setQuote] = useState(pending.current?.quote || null);
  const [customer, setCustomer] = useState(pending.current?.payload.customer || {});
  const [loading, setLoading] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [error, setError] = useState("");
  const [order, setOrder] = useState(null);
  const [lastReceipt, setLastReceipt] = useState(() => readReceipt());
  const [retrying, setRetrying] = useState(Boolean(pending.current));
  const [remember, setRemember] = useState(Boolean(pending.current?.remember));
  const [hasProfile, setHasProfile] = useState(false);
  const [profileNotice, setProfileNotice] = useState("");
  const [updates, setUpdates] = useState(null);
  const [updatesAttempt, setUpdatesAttempt] = useState(0);
  const deliveryTouched = useRef(false);
  const requestVersion = useRef(0);
  const busy = loading || placing;

  useEffect(() => {
    if (!guestToken) return;
    let active = true;
    fetchProfile(guestToken).then((profile) => {
      if (!active || !profile) return;
      setHasProfile(true);
      if (!deliveryTouched.current && !pending.current) {
        setCustomer(profile); setRemember(true); setProfileNotice("Your saved delivery details are ready.");
      }
    }).catch(() => { /* Delivery details can still be entered manually. */ });
    return () => { active = false; };
  }, [guestToken]);

  useEffect(() => {
    if (stage !== "receipt" || !order || !lastReceipt) return;
    let active = true;
    setUpdates(null);
    fetchUpdates(lastReceipt).then((value) => { if (active) setUpdates(value); });
    return () => { active = false; };
  }, [stage, order, lastReceipt, updatesAttempt]);

  function rememberDelivery(attempt) {
    if (!guestToken) return;
    if (attempt.remember) {
      saveProfile(guestToken, attempt.payload.customer).then(() => {
        setHasProfile(true); setProfileNotice("Delivery details saved for your next visit.");
      }).catch(() => setProfileNotice("Your order is saved, but we couldn’t remember your delivery details."));
    } else if (hasProfile) {
      forgetProfile(guestToken).then(() => { setHasProfile(false); setProfileNotice("Saved delivery details removed."); })
        .catch(() => setProfileNotice("Your order is saved. Please try removing your saved details again later."));
    }
  }

  async function removeSavedDetails() {
    try {
      await forgetProfile(guestToken);
      setHasProfile(false); setRemember(false); setProfileNotice("Saved delivery details removed.");
    } catch { setProfileNotice("We couldn’t remove your saved details. Please try again."); }
  }

  async function beginCheckout() {
    const version = ++requestVersion.current;
    setStage("checkout"); setError(""); setQuote(null); setLoading(true);
    try { const result = await fetchQuote(items); if (version === requestVersion.current) setQuote(result); }
    catch (failure) { if (version === requestVersion.current) setError(failure instanceof CheckoutError ? failure.message : "Checkout is unavailable. Please try again."); }
    finally { if (version === requestVersion.current) setLoading(false); }
  }

  async function placeOrder(event) {
    event.preventDefault();
    if (submitting.current || !quote) return;
    setError("");
    let attempt = pending.current;
    if (!attempt) {
      try {
        attempt = createAttempt(quote, { ...customer, country: "Nigeria" });
        attempt.remember = remember;
        if (guestToken) attempt.payload.cart_token = guestToken;
        savePending(attempt);
        pending.current = attempt;
      } catch {
        setError("Your browser couldn’t save this checkout attempt. Please enable session storage and try again.");
        return;
      }
    }
    submitting.current = true;
    setPlacing(true); setRetrying(true);
    try {
      const confirmed = await submitOrder(attempt);
      setOrder(confirmed); setStage("receipt");
      onPlaced(confirmed);
      rememberDelivery(attempt);
      setLastReceipt({ id: confirmed.id, token: attempt.payload.access_token });
      try { saveReceipt(confirmed, attempt); } catch { /* Keep the pending attempt recoverable. */ }
      pending.current = null;
      setRetrying(false); setCustomer({});
    } catch (failure) {
      if (failure instanceof CheckoutError && failure.status >= 400 && failure.status < 500) {
        try { clearPending(); } catch { /* The next attempt overwrites it. */ }
        pending.current = null; setRetrying(false); setQuote(null);
        setError(failure.message);
      } else {
        setError("We couldn’t confirm whether your order was saved. Use Retry order to check safely; you won’t be charged online.");
      }
    } finally { submitting.current = false; setPlacing(false); }
  }

  async function viewReceipt() {
    const version = ++requestVersion.current;
    setError(""); setLoading(true);
    try { const result = await fetchReceipt(lastReceipt); if (version === requestVersion.current) { setOrder(result); setStage("receipt"); } }
    catch { if (version === requestVersion.current) setError("We couldn’t retrieve your last order. Please try again."); }
    finally { if (version === requestVersion.current) setLoading(false); }
  }

  function backToBag() { requestVersion.current += 1; setStage("bag"); setError(""); setQuote(null); setLoading(false); }
  const paymentPaid = updates?.payment?.status === "paid" || order?.payment_status === "paid";

  return <dialog ref={dialog} className="bag" aria-labelledby="bag-heading" onCancel={(event) => { if (placing) event.preventDefault(); }} onClose={() => { if (!pending.current) backToBag(); }}>
    <div className="bag-heading"><h2 id="bag-heading">{stage === "receipt" ? "Order confirmed" : stage === "checkout" ? "Checkout" : <>Your bag <span>({count})</span></>}</h2>
      <button autoFocus disabled={placing} onClick={() => dialog.current.close()} aria-label="Close bag">✕</button></div>
    <ol className="checkout-steps" aria-label="Checkout progress">{["Bag", "Delivery", "Confirmed"].map((label, index) => {
      const current = stage === "bag" ? 0 : stage === "checkout" ? 1 : 2;
      return <li key={label} className={index <= current ? "complete" : ""} aria-current={index === current ? "step" : undefined}><span>{index < current ? "✓" : index + 1}</span>{label}</li>;
    })}</ol>
    {error && <p className="checkout-error" role="alert">{error}</p>}
    {stage === "bag" && <>
      <p className="bag-note">Your everyday essentials, ready when you are.</p>
      <p className={`bag-save-status ${cartStatus === "local" ? "device-only" : ""}`} role="status">{cartStatus === "saved" ? "✓ Your bag is saved" : cartStatus === "saving" ? "Saving your bag…" : cartStatus === "updated" ? "Your saved bag was updated. Please review it." : cartStatus === "loading" ? "Loading your saved bag…" : "Your bag is saved on this device"}</p>
      {items.length === 0 ? <p className="state">Your next favourite is waiting. Explore the collection to fill your bag.</p> : <>
        <ul className="bag-items">{items.map((product) => <li key={product.id}><img src={product.image_url} alt="" width="80" height="60" />
          <div><h3>{product.name}</h3><p>{formatPrice(product.price, product.currency)}</p><div className="quantity">
            <button aria-label={`Remove one ${product.name}`} onClick={() => onQuantity(product, -1)}>−</button><span>{product.quantity}</span>
            <button aria-label={`Add one ${product.name}`} disabled={product.quantity >= product.stock || product.quantity >= 99} onClick={() => onQuantity(product, 1)}>+</button></div></div></li>)}</ul>
        <div className="bag-total"><span>Subtotal</span><strong>{formatPrice(cartTotal(items))}</strong></div>
        <button className="primary-button continue-button" disabled={busy} onClick={beginCheckout}>Continue to checkout</button>
        <p className="bag-note">Pay on delivery · Final prices and delivery fees are checked at checkout.</p>
      </>}
      {lastReceipt && <button className="secondary-button continue-button" disabled={busy} onClick={viewReceipt}>{loading ? "Loading order…" : "View your last order"}</button>}
    </>}
    {stage === "checkout" && <>
      <p className="bag-note">{retrying ? "A checkout attempt is waiting for confirmation. Retry the same order safely." : "Enter your delivery details. Payment is due when your order arrives."}</p>
      {loading && <p role="status">Checking prices and availability…</p>}
      {!quote && !loading && <button className="primary-button continue-button" onClick={beginCheckout}>Check prices and availability</button>}
      {quote && <form onSubmit={placeOrder}>
        <fieldset disabled={placing || retrying} className="delivery-fields"><legend>Delivery details</legend>
          {fields.map(({ name, label, ...props }) => <label key={name}>{label}<input {...props} name={name} required value={customer[name] || ""} onChange={(event) => { deliveryTouched.current = true; setCustomer((current) => ({ ...current, [name]: event.target.value })); }} /></label>)}
          <p className="bag-note">Delivery country: Nigeria</p>
        </fieldset>
        {guestToken && <div className="remember-delivery"><label><input type="checkbox" checked={remember} disabled={placing || retrying} onChange={(event) => { deliveryTouched.current = true; setRemember(event.target.checked); }} />Remember my delivery details</label><p>Save your details for faster checkout from this browser.</p>
          {hasProfile && <button className="text-button" type="button" disabled={placing || retrying} onClick={removeSavedDetails}>Forget saved details</button>}</div>}
        {profileNotice && <p className="bag-note" role="status">{profileNotice}</p>}
        <h3 className="checkout-section-title">Order summary</h3>
        <ul className="checkout-lines">{quote.items.map((item) => <li key={item.product_id}><span>{item.name} × {item.quantity}</span><strong>{formatPrice(item.line_total_kobo / 100)}</strong></li>)}</ul>
        <Totals quote={quote} />
        <div className="payment-method"><strong>Pay on delivery</strong><p>No online payment is collected. Your order will remain unpaid until payment is collected on delivery.</p></div>
        <button className="primary-button continue-button" type="submit" disabled={placing}>{placing ? "Placing your order…" : retrying ? "Retry order" : "Place order · Pay on delivery"}</button>
      </form>}
      {!retrying && <button className="secondary-button continue-button" disabled={busy} onClick={backToBag}>Back to bag</button>}
    </>}
    {stage === "receipt" && order && <div className="order-confirmation" role="status">
      <div className="confirmation-check" aria-hidden="true">✓</div><h3>Thank you, {order.customer.name}.</h3>
      <p>Your order has been saved. Keep the reference below for your records.</p><p className="order-reference">{order.reference}</p>
      <p>{order.customer.address}<br />{order.customer.city}, {order.customer.state}, Nigeria</p>
      <Totals quote={order} paid={paymentPaid} /><p className={`payment-method ${paymentPaid ? "payment-paid" : ""}`}><strong>{paymentPaid ? "Payment received on delivery." : "Payment due on delivery."}</strong><br />No online payment has been taken.</p>
      {profileNotice && <p className="bag-note">{profileNotice}</p>}
      <div className="order-timeline"><div className="timeline-heading"><h3>Order updates</h3><button className="text-button" onClick={() => setUpdatesAttempt((value) => value + 1)}>Refresh</button></div>
        {!updates && <p className="bag-note">Checking your latest order updates…</p>}
        {updates?.unavailable && <p className="bag-note">Some updates are temporarily unavailable. Your order is still saved.</p>}
        {updates?.events.length > 0 && <ol>{updates.events.map((event) => <li key={event.id}><span aria-hidden="true">✓</span><div><strong>{event.message}</strong><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleString("en-NG")}</time></div></li>)}</ol>}
      </div>
      <button className="primary-button continue-button" onClick={() => { backToBag(); dialog.current.close(); }}>Continue shopping</button>
    </div>}
    {stage === "bag" && <button className="secondary-button continue-button" onClick={() => dialog.current.close()}>Continue shopping</button>}
  </dialog>;
}
