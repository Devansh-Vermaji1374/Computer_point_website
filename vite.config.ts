import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '');
  return {
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    proxy: {
      '/api': env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8001',
    },
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: 'react-vendor', test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/, priority: 20 },
            { name: 'charts-vendor', test: /node_modules[\\/](recharts|d3-[^\\/]+)[\\/]/, priority: 15 },
            { name: 'motion-vendor', test: /node_modules[\\/]framer-motion[\\/]/, priority: 15 },
            { name: 'icons-vendor', test: /node_modules[\\/]lucide-react[\\/]/, priority: 15 },
            { name: 'vendor', test: /node_modules[\\/]/, priority: 1 },
          ],
        },
      },
    },
  },
  };
});
