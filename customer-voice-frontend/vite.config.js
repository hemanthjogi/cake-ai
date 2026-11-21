import { fileURLToPath } from 'node:url'
﻿import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const frontendRoot = fileURLToPath(new URL('.', import.meta.url))
const studioFrontendRoot = fileURLToPath(new URL('../cake-3d-studio/frontend/', import.meta.url))
const threeModule = fileURLToPath(new URL('./node_modules/three/build/three.module.js', import.meta.url))
const threeAddons = fileURLToPath(new URL('./node_modules/three/examples/jsm/', import.meta.url))

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: [
      { find: /^three$/, replacement: threeModule },
      { find: /^three\/addons\//, replacement: threeAddons },
    ],
  },
  server: {
    host: '127.0.0.1',
    port: 5174,
    strictPort: true,
    allowedHosts: ['.trycloudflare.com'],
    fs: {
      allow: [frontendRoot, studioFrontendRoot],
    },
  },
})
