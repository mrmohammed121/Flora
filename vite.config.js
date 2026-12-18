import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 5173,
    host: true,
    watch: {
      ignored: [
        '**/plant_disease_system/**',
        '**/plantdoc/**',
        '**/plant-disease-detector/**',
        '**/FloraScan_Mini_Project_Documentation/**',
        '**/PROJECT_REPORT_TECHNICAL_DATA/**',
        '**/docs/**',
        '**/dist/**',
      ],
    },
  },
  optimizeDeps: {
    entries: ['index.html'],
  },
});
