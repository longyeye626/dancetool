import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// 工具只在本机跑（AGENTS.md R16）：host 固定 127.0.0.1，不监听 0.0.0.0。
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
  },
});
