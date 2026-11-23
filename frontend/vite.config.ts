import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'
import { parseEnv } from './src/config/env.ts'

/**
 * Fails a production build whose environment the app would reject at start,
 * so a misconfigured site is never deployed. It also guarantees index.html's
 * %VITE_SITE_URL% placeholders are filled: Vite leaves unknown ones as they are.
 */
function validateEnv(): Plugin {
  return {
    name: 'phishai:validate-env',
    apply: 'build',
    configResolved(config) {
      try {
        parseEnv(config.env)
      } catch (error) {
        const reason = error instanceof Error ? error.message : String(error)
        throw new Error(`Invalid build environment: ${reason} See frontend/.env.example.`, { cause: error })
      }
    },
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), validateEnv()],
  build: {
    sourcemap: true,
    // The polyfill fetches preloads with fetch(), which the CSP's connect-src
    // (API and Cognito only) blocks; every supported browser has modulepreload.
    modulePreload: { polyfill: false },
  },
})
