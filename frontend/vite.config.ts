import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the UI calls the FastAPI backend on :8000.
// In production set VITE_API_BASE to the Lambda Function URL, or serve dist/ from the backend.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:8000" } },
});
