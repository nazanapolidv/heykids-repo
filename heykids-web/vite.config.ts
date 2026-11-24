import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  // Proxy opcional, solo para `npm run dev`. Sirve para probar contra un backend
  // en otro host por http (staging por Tailscale): si el navegador le habla
  // directo a esa IP desde localhost, son sitios distintos y descarta las
  // cookies de sesión y de CSRF (SameSite=Lax), así que no se puede ni iniciar
  // sesión. Con el proxy, el navegador solo ve localhost:5173 y las cookies
  // quedan en el mismo sitio. Uso: VITE_API_BASE_URL=/api y
  // VITE_DEV_API_PROXY=http://<host-del-backend>:8000 en `.env.local`.
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  const proxyTarget = env.VITE_DEV_API_PROXY

  return {
    plugins: [react()],
    server: {
      port: Number(process.env.PORT) || 5173,
      proxy: proxyTarget ? { '/api': { target: proxyTarget, changeOrigin: true } } : undefined,
    },
    test: {
      environment: 'jsdom',
      include: ['src/**/*.test.{ts,tsx}'],
      setupFiles: ['src/test/setup.ts'],
      // Los .scss de los componentes no aportan a los tests y vitest no los procesa.
      css: false,
      restoreMocks: true,
    },
  }
})
