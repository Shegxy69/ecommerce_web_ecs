# ShopStack on ECS

A React storefront and six FastAPI services for guest shopping on ECS Fargate, using Nigerian naira (NGN) and pay on delivery.

## What works

| Service | Behaviour |
| --- | --- |
| Frontend | Search, categories with counts, stock badges, product details, saved-bag status, delivery checkout, remembered delivery details, private receipts, and order updates. |
| Products | Twenty seeded products with bundled illustrations; public catalog/details/categories; API-key-protected product creation, price edits, and stock updates. |
| Cart | Private persistent guest bags; product IDs and quantities only; current database prices; revision checks prevent stale saves. |
| Users | Private delivery profiles that customers can remember, update, or forget without creating an account. |
| Orders | Server quotes, delivery details, atomic order/stock/bag updates, duplicate-request protection, private receipts, and order timeline events. |
| Payments | Pay-on-delivery status and an admin-only record of cash collected. Repeated collection requests do not create duplicate records. |
| Notifications | Private in-app timelines for order confirmation, payment due, and payment collected. |

No online payment provider is required. Payment collection and delivery are manual; the app records their payment status. It does not send email or SMS.

## Local development

Use Python 3.12 and Node.js 20, matching CodeBuild. Every backend uses the same fully hashed dependency set.

```sh
python3.12 -m venv .venv-app
.venv-app/bin/python -m pip install --only-binary :all: --require-hashes -r app/product-service/requirements.lock
cd app/frontend
npm ci --ignore-scripts
cd ../..
bash tools/run-local.sh
```

Open the URL printed by Vite. The launcher starts all seven services, uses local SQLite at `.local-data/shopstack.db`, and stops its services when interrupted. That data directory is ignored by Git. It refuses to start with `DATABASE_URL` set, so the local preview cannot accidentally write to RDS.

To use different ports or an existing Python environment:

```sh
SHOPSTACK_PYTHON=/path/to/python SHOPSTACK_API_BASE=8100 SHOPSTACK_FRONTEND_PORT=5174 bash tools/run-local.sh
```

When starting APIs individually, they use `~/.shopstack/products.db` locally unless `SQLITE_PATH` is set. All APIs must use the same absolute SQLite path. Start product-service first to seed the catalog.

| Local API | Default port | Vite override |
| --- | --- | --- |
| Products | 8000 | `PRODUCT_SERVICE_URL` |
| Orders | 8001 | `ORDER_SERVICE_URL` |
| Cart | 8002 | `CART_SERVICE_URL` |
| Users | 8003 | `USER_SERVICE_URL` |
| Payments | 8004 | `PAYMENT_SERVICE_URL` |
| Notifications | 8005 | `NOTIFICATION_SERVICE_URL` |

## Guest shopping flow

1. Add products to **Your bag**. A private browser session saves the bag through cart-service, with a local copy if syncing is unavailable.
2. Select **Continue to checkout**. Order-service retrieves authoritative prices and availability and includes the configured delivery fee.
3. Enter a Nigerian delivery address. Optionally select **Remember my delivery details**; user-service saves them privately for this browser. **Forget saved details** removes that profile.
4. Select **Place order · Pay on delivery**. One database transaction checks stock, saves the order, decreases stock, removes purchased bag quantities and creates timeline events.
5. Keep the order reference. The confirmation shows the amount due; **View your last order** retrieves the private receipt and payment/timeline updates in the same browser tab.

The browser stores unfinished submissions in session storage before sending them. **Retry order** reuses the same UUID `Idempotency-Key`, token and payload after a lost response, including after a refresh. It returns the saved order without reducing stock again. Prices or delivery changes return 409 and require reviewing the updated total before another attempt.

Guest/profile tokens are random 256-bit credentials. Database tables store their SHA-256 hashes. Private receipt tokens travel in the Authorization header, never in URLs. Responses containing customer, bag, payment or timeline data use `Cache-Control: no-store`. The frontend never receives an administration key.

## API operations

| Endpoint | Purpose and access |
| --- | --- |
| `GET /products`, `/products/{id}`, `/products/categories` | Public catalog, details and category counts. Images are under `/products/images/*`. |
| `POST /products`, `PATCH /products/{id}` | Product administration; `X-API-Key` must match `PRODUCT_ADMIN_KEY`. PATCH supports name, description, category, price and stock. |
| `GET/PUT/DELETE /cart` | Read, replace or clear a guest bag using its Bearer token. PUT takes `items` and the last returned `revision`. |
| `GET/PUT/DELETE /users/me` | Read, save or forget delivery details using the guest Bearer token. |
| `POST /orders/quote` | Current prices, stock and delivery totals for product IDs and quantities. |
| `POST /orders/checkout` | Items, customer delivery details, `expected_total_kobo`, `payment_method=pay_on_delivery`, private `access_token`, and optional `cart_token`; requires a UUID `Idempotency-Key` header. |
| `GET /orders/{id}` | Private order receipt using its access token as a Bearer token. |
| `GET /payments/{order_id}` | Payment due/collected status using the order receipt Bearer token. |
| `POST /payments/{order_id}/collect` | Administrative recording of cash already received. `amount_kobo` must equal the order total; `X-API-Key` must match `PAYMENT_ADMIN_KEY`. |
| `GET /notifications?order_id={id}` | In-app order timeline using the order receipt Bearer token. |

The public `/users`, `/orders`, `/payments` and `/notifications` roots return capabilities, never customer/order lists. `/cart` without a token returns public session information and no saved contents.

Prices and totals are integer kobo in storage and checkout APIs. The public product catalog also exposes formatted-unit numeric `price` values for the storefront. Delivery is free by default; set `DELIVERY_FEE_KOBO` on order-service for a flat charge (for example, `250000` means ₦2,500).

## RDS and ECS configuration

All six backends require a PostgreSQL `DATABASE_URL` in production and never fall back to local SQLite. Inject the existing `ecommerce/db` secret's `url` JSON key:

```json
{"name": "DATABASE_URL", "valueFrom": "<SECRET_ARN>:url::"}
```

Keep the real URL in Secrets Manager, for example `postgresql://<USER>:<URL_ENCODED_PASSWORD>@<RDS_ENDPOINT>:5432/ecommerce?sslmode=verify-full`. Replace the ARN placeholder in the deployed revisions. The saved execution-role policy permits `ecommerce/*` secrets; verify that it matches the chosen secret. Fargate platform 1.4.0 or newer supports JSON-key injection.

Product administration also requires `PRODUCT_ADMIN_KEY`. Payment administration requires `PAYMENT_ADMIN_KEY`; the supplied payment task template maps it to the existing secret's `PRODUCT_ADMIN_KEY` JSON field for this demo. A separate payment-administration credential can be injected instead. Administration stays disabled if the relevant key is absent.

**Updating these repository JSON templates does not change running ECS tasks.** Before deploying these images, register/use revisions that inject DATABASE_URL for cart, user, order, payment and notification services, and PAYMENT_ADMIN_KEY for the payment service. Keep the product service's existing secret mappings. The current pipeline deploys an image using the service's task configuration; it does not apply these JSON templates automatically.

The backends deliberately share the existing catalog database for this demo, allowing order creation, stock changes and bag clearing to commit together. They create `products`, `guest_carts`, `customer_profiles`, `checkout_orders`, `cash_payments` and `order_events` as needed; no existing tables are deleted. The database role needs the corresponding creation/read/write rights. Use separate database roles and a migration process when hardening the deployment.

Each service image includes AWS's public [us-east-1 RDS CA bundle](https://truststore.pki.rds.amazonaws.com/us-east-1/us-east-1-bundle.pem). Connections verify the server hostname and certificate; TLS cannot be disabled. Set `DATABASE_SSL_ROOT_CERT` to an appropriate trusted PEM file for another region or test database.

The RDS security group must allow port 5432 from the ECS security group. Route both each root and its subpaths (`/products`, `/products/*`, `/orders`, `/orders/*`, and equivalent rules for cart/users/payments/notifications) to the matching service on port 8000. Keep `/` and frontend assets routed to frontend on port 8080. The browser uses these same-origin paths, so no internal hostname or CORS configuration is exposed to visitors.

Keep `/health` for process liveness. `/ready` checks the database and required tables; a database outage returns 503 while the process remains alive and can recover. Use HTTPS for customer delivery details. Configure fulfilment, cancellation/refund workflows and external notifications separately if needed.

## Validation

```sh
# Run from each backend directory, using the environment above:
python -m pytest -q tests

# Run from app/frontend:
npm test
npm run build

# Run the complete isolated shopping flow from the repository root:
.venv-app/bin/python tools/check_shopping_flow.py
```

The cross-service check seeds a real local catalog, saves a profile and bag, checks out, verifies stock/bag changes and ownership, retries the order, records cash collection once, and retrieves the resulting timeline. It does not access AWS or process a real payment. PostgreSQL connection and row-lock behaviour also have focused unit tests; running against live RDS remains a deployment check.

The standalone `database.py` helpers in cart/user/payment/notification services are identical so each existing Docker build context stays self-contained; the integration check verifies they have not drifted.

All six locks include `opentelemetry-api==1.45.2` and verified PyPI hashes. CodeBuild keeps hash verification, pip-audit without the old exclusion, Bandit and blocking scans for fixable HIGH/CRITICAL image vulnerabilities. Source changes do not register ECS revisions or deploy images; use the existing CodePipeline workflow after updating the task configuration.
