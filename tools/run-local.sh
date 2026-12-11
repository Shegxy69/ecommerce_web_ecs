#!/usr/bin/env bash
set -euo pipefail

SHOPSTACK_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SHOPSTACK_PYTHON="${SHOPSTACK_PYTHON:-$SHOPSTACK_ROOT/.venv-app/bin/python}"
SHOPSTACK_API_BASE="${SHOPSTACK_API_BASE:-8000}"
SHOPSTACK_FRONTEND_PORT="${SHOPSTACK_FRONTEND_PORT:-5173}"

if [[ ! -x "$SHOPSTACK_PYTHON" ]]; then
  echo "Create .venv-app and install the product requirements.lock first (see README)."
  exit 1
fi
if [[ ! -d "$SHOPSTACK_ROOT/app/frontend/node_modules" ]]; then
  echo "Run npm ci --ignore-scripts in app/frontend first."
  exit 1
fi
if [[ -n "${DATABASE_URL:-}" ]]; then
  echo "Unset DATABASE_URL to run this isolated local preview."
  exit 1
fi

"$SHOPSTACK_PYTHON" - "$SHOPSTACK_API_BASE" "$SHOPSTACK_FRONTEND_PORT" <<'PY'
import socket
import sys
ports = list(range(int(sys.argv[1]), int(sys.argv[1]) + 6)) + [int(sys.argv[2])]
if len(set(ports)) != 7:
    raise SystemExit("Choose seven distinct local ports.")
for port in ports:
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
            listener.listen(1)
        except OSError:
            raise SystemExit(f"Port {port} is busy. Set SHOPSTACK_API_BASE and SHOPSTACK_FRONTEND_PORT to free ports.") from None
PY

export APP_ENV=local
export SQLITE_PATH="${SQLITE_PATH:-$SHOPSTACK_ROOT/.local-data/shopstack.db}"
SHOPSTACK_PIDS=()
cleanup() {
  if [[ ${#SHOPSTACK_PIDS[@]} -gt 0 ]]; then
    kill "${SHOPSTACK_PIDS[@]}" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

SHOPSTACK_SERVICES=(product-service order-service cart-service user-service payment-service notification-service)
for index in "${!SHOPSTACK_SERVICES[@]}"; do
  (
    cd "$SHOPSTACK_ROOT/app/${SHOPSTACK_SERVICES[$index]}"
    exec "$SHOPSTACK_PYTHON" -m uvicorn main:app --host 127.0.0.1 --port "$((SHOPSTACK_API_BASE + index))"
  ) &
  SHOPSTACK_PIDS+=("$!")
done

export PRODUCT_SERVICE_URL="http://127.0.0.1:$SHOPSTACK_API_BASE"
export ORDER_SERVICE_URL="http://127.0.0.1:$((SHOPSTACK_API_BASE + 1))"
export CART_SERVICE_URL="http://127.0.0.1:$((SHOPSTACK_API_BASE + 2))"
export USER_SERVICE_URL="http://127.0.0.1:$((SHOPSTACK_API_BASE + 3))"
export PAYMENT_SERVICE_URL="http://127.0.0.1:$((SHOPSTACK_API_BASE + 4))"
export NOTIFICATION_SERVICE_URL="http://127.0.0.1:$((SHOPSTACK_API_BASE + 5))"

echo "Local preview: http://127.0.0.1:$SHOPSTACK_FRONTEND_PORT (Ctrl+C stops all preview services)"
(
  cd "$SHOPSTACK_ROOT/app/frontend"
  exec npm run dev -- --host 127.0.0.1 --port "$SHOPSTACK_FRONTEND_PORT" --strictPort
) &
SHOPSTACK_PIDS+=("$!")
wait
