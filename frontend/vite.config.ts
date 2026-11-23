import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'
import { parseEnv } from './src/config/env.ts'
import { SITE_ONLY_MEDIA_POLICY, mediaPolicy } from './src/config/mediaPolicy.ts'

/**
 * Validates the build environment and writes the values the page needs into
 * index.html.
 *
 * A production build fails on an environment the app would reject at start,
 * so a misconfigured site is never deployed. That also guarantees index.html's
 * %VITE_SITE_URL% placeholders are filled (Vite leaves unknown ones as they
 * are) and that the media policy below lists the real audio origins. The dev
 * server keeps running on an invalid environment: the app shows its
 * configuration error page, and media is limited to the site.
 */
function siteEnvironment(): Plugin {
  let policy = SITE_ONLY_MEDIA_POLICY
  return {
    name: 'phishai:site-environment',
    configResolved(config) {
      try {
        policy = mediaPolicy(parseEnv(config.env).audioMediaOrigins)
      } catch (error) {
        const reason = error instanceof Error ? error.message : String(error)
        const message = `Invalid build environment: ${reason} See frontend/.env.example.`
        if (config.command === 'build') throw new Error(message, { cause: error })
        config.logger.warn(message)
      }
    },
    // First in <head>, before any script or media element, so it covers the whole page.
    transformIndexHtml: () => [
      { tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: policy }, injectTo: 'head-prepend' },
    ],
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), siteEnvironment()],
  build: {
    // No source maps in the published site.
    sourcemap: false,
    // The polyfill fetches preloads with fetch(), which the CSP's connect-src
    // (API and Cognito only) blocks; every supported browser has modulepreload.
    modulePreload: { polyfill: false },
  },
})
