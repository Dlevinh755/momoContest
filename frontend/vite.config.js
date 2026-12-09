import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Dev: `npm run dev` (cổng 5173) proxy API sang FastAPI :8000.
// Prod: `npm run build` → dist/, FastAPI tự phục vụ tại "/".
const api = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: { "/extract": api, "/jobs": api, "/health": api, "/place-img": api },
  },
});
