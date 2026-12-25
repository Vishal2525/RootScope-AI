import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const target = env.ROOTSCOPE_BACKEND || 'http://127.0.0.1:8000';
  const proxy = { '/api': { target, changeOrigin: true, rewrite: path => path.replace(/^\/api(?=\/|$)/, ''), timeout: 180000, proxyTimeout: 180000 } };
  return { plugins: [react()], server: { port: 5173, strictPort: true, proxy }, preview: { port: 4173, strictPort: true, proxy } };
});
