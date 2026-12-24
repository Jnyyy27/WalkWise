import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // The finished page goes to cloud/static/, where the Python app serves it.
  build: { outDir: '../static', emptyOutDir: true, chunkSizeWarningLimit: 1000 },
  // "npm run dev": send API calls to the Python app on this computer.
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
