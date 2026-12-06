import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Khi phát triển: `npm run dev` (cổng 5173), mọi lời gọi /api được chuyển tới FastAPI ở cổng 8000.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: Object.fromEntries(['/api', '/docs', '/openapi.json'].map((p) => [p, process.env.DCG_API || 'http://localhost:8000'])),
  },
  build: { outDir: 'dist', chunkSizeWarningLimit: 1500 },
})
