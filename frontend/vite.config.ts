import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
const target = process.env.SHOP_API_TARGET || 'http://127.0.0.1:8000'
export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    proxy: { '/api': { target, rewrite: (path) => path.slice(4) }, '/media': { target } },
  },
})
