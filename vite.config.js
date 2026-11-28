import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // Le dossier parent contient une configuration PostCSS étrangère au projet :
  // on déclare explicitement une configuration vide pour ne pas l'hériter.
  css: { postcss: { plugins: [] } },
  server: {
    port: 5173,
    host: '127.0.0.1',
  },
})
