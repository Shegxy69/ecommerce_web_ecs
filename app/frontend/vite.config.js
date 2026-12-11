import { defineConfig } from "vite";

export default defineConfig({
  server: {
    proxy: {
      "/products": { target: process.env.PRODUCT_SERVICE_URL || "http://127.0.0.1:8000", changeOrigin: true },
      "/orders": { target: process.env.ORDER_SERVICE_URL || "http://127.0.0.1:8001", changeOrigin: true },
      "/cart": { target: process.env.CART_SERVICE_URL || "http://127.0.0.1:8002", changeOrigin: true },
      "/users": { target: process.env.USER_SERVICE_URL || "http://127.0.0.1:8003", changeOrigin: true },
      "/payments": { target: process.env.PAYMENT_SERVICE_URL || "http://127.0.0.1:8004", changeOrigin: true },
      "/notifications": { target: process.env.NOTIFICATION_SERVICE_URL || "http://127.0.0.1:8005", changeOrigin: true },
    },
  },
});
