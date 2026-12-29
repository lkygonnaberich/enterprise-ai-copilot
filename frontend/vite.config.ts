import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

function backendPort() {
  // 只允许改变回环端口，开发代理不能把模拟身份或会话发往其他主机。
  const raw = process.env.COPILOT_PORT || '8000'
  const port = Number(raw)
  if (!/^[1-9]\d{0,4}$/.test(raw) || port > 65535 || port === 5173)
    throw new Error('请将 COPILOT_PORT 设为后端端口（1–65535，不能与 Vite 的 5173 相同）。')
  return port
}

export default defineConfig(({command}) => ({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:' + (command === 'serve' ? backendPort() : 8000) },
  },
}))
