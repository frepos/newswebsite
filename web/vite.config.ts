import react from '@vitejs/plugin-react';
import {defineConfig} from 'vite';
import {VitePWA} from 'vite-plugin-pwa';

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      strategies: 'generateSW',
      registerType: 'autoUpdate',
      injectRegister: false,
      workbox: {
        inlineWorkboxRuntime: true,
        navigateFallbackDenylist: [/^\/api(?:\/|$)/, /^\/health$/],
        globPatterns: ['**/*.{js,css,html,svg,png,ttf}'],
      },
      manifest: {
        id: '/',
        name: 'اخبار ایران',
        short_name: 'اخبار ایران',
        lang: 'fa',
        dir: 'rtl',
        display: 'standalone',
        start_url: '/newsreader',
        scope: '/',
        background_color: '#f4f5f7',
        theme_color: '#2554d6',
        icons: [
          {src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png'},
          {src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png'},
          {src: '/icons/maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable'},
        ],
      },
    }),
  ],
  server: {
    host: '127.0.0.1',
    port: 5174,
    strictPort: true,
    proxy: {'/api': 'http://127.0.0.1:8011', '/health': 'http://127.0.0.1:8011'},
  },
});
