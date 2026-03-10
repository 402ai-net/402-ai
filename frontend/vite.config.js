import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { vitePrerenderPlugin } from 'vite-prerender-plugin';

export default defineConfig({
  plugins: [
    react(),
    vitePrerenderPlugin({
      renderTarget: '#root',
      prerenderScript: './src/prerender.jsx',
      additionalPrerenderRoutes: [
        '/',
        '/doc',
        '/catalog',
        '/ai-for-hire',
        '/topup',
        '/pay-openai-api-with-bitcoin',
        '/pay-openai-api-with-crypto',
        '/pay-openai-api-with-sats',
        '/openai-api-without-credit-card',
        '/pay-claude-api-with-crypto',
      ],
    }),
  ],
  server: {
    proxy: {
      '/api/v1': 'http://127.0.0.1:3000',
    },
  },
});
