import path from 'path';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(() => {
    return {
      base: '/static/autograde-pro/',
      server: {
        port: 3000,
        host: '0.0.0.0',
        proxy: {
          '/auth': 'http://127.0.0.1:8000',
          '/token': 'http://127.0.0.1:8000',
          '/configs': 'http://127.0.0.1:8000',
          '/dashboard': 'http://127.0.0.1:8000',
          '/storage': 'http://127.0.0.1:8000',
          '/tasks': 'http://127.0.0.1:8000',
          '/chaoxing': 'http://127.0.0.1:8000',
          '/courses': 'http://127.0.0.1:8000',
          '/classes': 'http://127.0.0.1:8000',
          '/crawl': 'http://127.0.0.1:8000',
          '/data': 'http://127.0.0.1:8000',
          '/assignments': 'http://127.0.0.1:8000',
        },
      },
      plugins: [react()],
      build: {
        outDir: path.resolve(__dirname, '../static/autograde-pro'),
        emptyOutDir: true,
        assetsDir: 'assets',
      },
      resolve: {
        alias: {
          '@': path.resolve(__dirname, '.'),
        }
      }
    };
});
