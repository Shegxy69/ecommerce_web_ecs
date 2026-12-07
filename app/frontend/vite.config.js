import { defineConfig } from "vite";

export default defineConfig({
  server: {
    proxy: { "/products": { target: process.env.PRODUCT_SERVICE_URL || "http://127.0.0.1:8000", changeOrigin: true } },
  },
});
