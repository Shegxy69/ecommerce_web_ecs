# ShopStack on ECS

React storefront and six FastAPI services for an ECS Fargate ecommerce demo.

The public product service contains 20 sample products with Nigerian naira (NGN) prices, descriptions, categories, stock, and original bundled SVG illustrations. The storefront fetches `/products` from the same origin and supports search, category filters, price sorting, and a bag saved on the visitor's device. Checkout is not implemented. The other five backend services still expose their existing demo endpoints.

## Local development

Use Python 3.12 (the same version as CodeBuild) and Node.js 20.

```sh
python3.12 -m venv .venv-app
.venv-app/bin/python -m pip install --only-binary :all: --require-hashes -r app/product-service/requirements.lock
cd app/product-service
../../.venv-app/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```sh
cd app/frontend
npm ci --ignore-scripts
npm run dev
```

Open the URL printed by Vite. Its development proxy forwards `/products` and `/products/images/*` to port 8000. Set `PRODUCT_SERVICE_URL` before running Vite if the API runs elsewhere.

Without `DATABASE_URL`, local mode uses SQLite at `~/.shopstack/products.db`; override its location with `SQLITE_PATH`. Sample rows are inserted only when their slugs do not already exist, preserving existing data and edits. Prices are stored as integer kobo.

## RDS and ECS configuration

Production requires a PostgreSQL `DATABASE_URL`. It never falls back to local SQLite. The product task definition includes a Secrets Manager placeholder:

```json
{"name": "DATABASE_URL", "valueFrom": "<SECRET_ARN>:url::"}
```

Replace `<SECRET_ARN>` with the ARN of the existing `ecommerce/db` secret. Its `url` JSON key should contain `postgresql://<USER>:<URL_ENCODED_PASSWORD>@<RDS_ENDPOINT>:5432/ecommerce?sslmode=verify-full`. Keep the actual URL in Secrets Manager. The existing execution-role policy permits `ecommerce/*` secrets; check that it matches the selected secret. Use Fargate platform 1.4.0 or newer for JSON-key secret injection.

The RDS security group must allow PostgreSQL port 5432 from the ECS security group. The product service creates its `products` table and seeds missing products on startup, so its database user needs permission to create that table and read/write it. Existing tables are not altered. `/health` checks the process; `/ready` checks the database. A startup database failure leaves the process alive and subsequent requests retry the connection.

Connections verify the server hostname and certificate using AWS's bundled [us-east-1 RDS public CA certificates](https://truststore.pki.rds.amazonaws.com/us-east-1/us-east-1-bundle.pem). For another region or a local PostgreSQL test server, set `DATABASE_SSL_ROOT_CERT` to the appropriate trusted PEM bundle. TLS cannot be disabled.

The ALB must send both `/products` and `/products/*` to `product-service-tg` on port 8000; the default rule sends frontend assets and `/` to `frontend-tg` on port 8080. This serves images and API data through the visitor's existing origin, without exposing an internal service hostname or requiring CORS. Configure the product target group's health-check path as `/ready` to check database readiness.

Visitors can browse without authentication. `POST /products` requires an `X-API-Key` matching `PRODUCT_ADMIN_KEY`; writes stay disabled when that environment variable is absent. If product administration is needed, inject a separate key through Secrets Manager. Never put the administration key in frontend code.

## Dependency locks and validation

All six Python services explicitly pin `opentelemetry-api==1.45.2` in both `requirements.txt` and `requirements.lock`, using the wheel and source SHA-256 hashes published on [PyPI](https://pypi.org/project/opentelemetry-api/1.45.2/). The product lock also includes the PostgreSQL driver and its complete hashed dependency tree. Hash verification remains enabled in CodeBuild and Docker.

```sh
# Run from each Python service directory with its dependencies installed:
python -m pytest -q tests

# Run from app/frontend:
npm test
npm run build
```

The existing temporary `pip-audit` and Trivy bypass settings in `deploy/buildspecs/` were left unchanged for the separate pipeline correction. After correcting them, run the audit without the OpenTelemetry CVE exclusion. These source changes do not register ECS task revisions, update the live RDS database, or deploy images; use the existing CodePipeline workflow to build and deploy them.
