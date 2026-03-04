import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { vitePrerenderPlugin } from 'vite-prerender-plugin';

export default defineConfig({
  plugins: [
    react(),
    vitePrerenderPlugin({
      renderTarget: '#root',
      prerenderScript: './src/prerender.jsx',
      additionalPrerenderRoutes: ['/', '/doc', '/catalog', '/ai-for-hire', '/topup'],
    }),
  ],
  server: {
    proxy: {
      '/api/v1': 'http://127.0.0.1:3000',
    },
  },
});
