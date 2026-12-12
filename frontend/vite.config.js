import { env } from 'node:process'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const proxy = {
  '/api': { target: env.SM_DEV_API_ORIGIN || 'http://127.0.0.1:8000', changeOrigin: false },
}

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
})
