import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { readFileSync } from 'node:fs'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // the app's version, shown in Settings beside "beta"
  define: { __APP_VERSION__: JSON.stringify(JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8')).version) },
  // ../shared holds code the phone app uses too (brand icons, the story's words)
  server: { fs: { allow: ['..'] } },
})
