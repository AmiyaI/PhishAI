import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { relative, resolve } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import { ConfigError, parseEnv } from './src/config/env.ts'
import { routePreloadSource } from './scripts/route-preload.ts'
import { prerenderSite } from './scripts/prerender.ts'
import { readRewrites, serve } from './scripts/rewrites.ts'
import { HERO_PICTURES, HERO_ROUTE } from './src/features/landing/heroPictures.ts'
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
        const parsed = parseEnv(config.env)
        // The app turns an invalid social sign-in setting off rather than failing; a build refuses it.
        if (parsed.auth?.social.status === 'invalid') throw new ConfigError(parsed.auth.social.reason)
        policy = mediaPolicy(parsed.audioMediaOrigins)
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

/**
 * Every module that holds something of team mode, and what a build without it reads instead: the
 * one door into its pages (main.tsx imports nothing else of them but the invitation link), the
 * API calls, and the checks of their answers.
 */
const TEAM_MODULES: Readonly<Record<string, string>> = {
  '/src/features/team/feature.ts': 'export const teamFeature = null',
  '/src/api/teamCalls.ts': 'export const teamCalls = () => ({})',
  '/src/api/teamResponseSchemas.ts': 'export const RESPONSES = {}\nexport const SCHEMAS = {}',
}
const STYLES = '/src/styles/index.css'

/**
 * Leaves team mode out of a build for an environment without it (VITE_TEAM_MODE not `on`).
 *
 * The app already drops the feature where the variable is not set, but the bundler still
 * writes files for some of the pages the dropped code would have loaded, and Tailwind writes a
 * rule for every class name it finds in the folder. Nothing uses them, yet they would be
 * published. So such a build reads neither the modules above nor the folder's class names
 * (e2e/team-off.spec.ts). Before Tailwind in the list of plugins, which reads the stylesheet next.
 */
function withoutTeams(): Plugin {
  let off = true
  return {
    name: 'phishai:without-teams',
    apply: 'build',
    enforce: 'pre',
    configResolved(config) {
      off = (config.env as Record<string, string | undefined>).VITE_TEAM_MODE !== 'on'
    },
    load(id) {
      const module = Object.keys(TEAM_MODULES).find((path) => id.endsWith(path))
      return off && module ? TEAM_MODULES[module] : null
    },
    transform: (code, id) => (off && id.endsWith(STYLES) ? `${code}\n@source not '../features/team';\n` : null),
  }
}

/** The same for signing in with Google or Apple: the one door into it, and the adapter's part that starts and finishes the redirect. */
const SOCIAL_MODULES: Readonly<Record<string, string>> = {
  '/src/features/social/feature.tsx': 'export const socialFeature = () => null',
  '/src/auth/amplifyRedirect.ts': 'export const createRedirectSignIn = () => null',
}

/**
 * Leaves Google and Apple sign-in out of a build for an environment that offers neither
 * (VITE_SOCIAL_SIGN_IN not set), for the reasons and in the way of withoutTeams above
 * (e2e/social-off.spec.ts).
 */
function withoutSocialSignIn(): Plugin {
  let off = true
  return {
    name: 'phishai:without-social-sign-in',
    apply: 'build',
    enforce: 'pre',
    configResolved(config) {
      off = ((config.env as Record<string, string | undefined>).VITE_SOCIAL_SIGN_IN ?? '').trim() === ''
    },
    load(id) {
      const module = Object.keys(SOCIAL_MODULES).find((path) => id.endsWith(path))
      return off && module ? SOCIAL_MODULES[module] : null
    },
    transform: (code, id) => (off && id.endsWith(STYLES) ? `${code}\n@source not '../features/social';\n` : null),
  }
}

/** The landing page's module: the route's code is split from the shell (src/app/routes.tsx) and preloaded on that route only. */
const LANDING_MODULE = 'src/features/landing/LandingPage.tsx'

/** The theme bootstrap the shell loads, synchronously, before anything paints (public/theme-init.js). */
const THEME_INIT = '/theme-init.js'

/**
 * Preloads the landing route's code and the hero's pictures, on that route
 * only, with no extra request.
 *
 * The site is one HTML shell for every route, so a preload link written into
 * it would make the sign in, legal and app pages download landing code and
 * art they never show. The shell already loads one small classic script
 * before anything paints: the theme bootstrap. The build emits that script
 * again, fingerprinted, with the route preload appended (script-src 'self',
 * no inline script) and points the shell at it. So on the landing route the
 * landing chunk and the hero's pictures start downloading the moment the
 * bootstrap runs, in parallel with the app's bundle and stylesheet (which the
 * browser found in the same HTML), at no cost of a request of their own. The
 * image links carry the page's own files, widths and sizes hints
 * (heroPictures.ts), so nothing is fetched twice. The development server
 * serves the plain bootstrap.
 */
function routePreload(): Plugin {
  let fileName: string | null = null
  let clientId = ''
  return {
    name: 'phishai:route-preload',
    apply: 'build',
    configResolved(config) {
      const env = config.env as Record<string, string | undefined>
      clientId = (env.VITE_COGNITO_CLIENT_ID ?? '').trim()
    },
    generateBundle: {
      // Before the HTML is written, so the shell can name the script.
      order: 'pre',
      handler(_options, bundle) {
        const outputs = Object.values(bundle)
        const assets = outputs.filter((output) => output.type === 'asset')
        const chunks = outputs.filter((output) => output.type === 'chunk')
        const url = (stem: string, width: number) => {
          const original = `src/features/landing/art/${stem}-${String(width)}.avif`
          const asset = assets.find((output) => output.originalFileNames.includes(original))
          if (!asset) throw new Error(`The route preload cannot find ${original} in the build.`)
          return `/${asset.fileName}`
        }
        // The landing chunk and every chunk it imports statically, less the entry and what the shell already preloads.
        const landing = chunks.find((chunk) => chunk.facadeModuleId?.endsWith(LANDING_MODULE))
        if (!landing) throw new Error(`The route preload cannot find the chunk for ${LANDING_MODULE}; is it still split from the shell?`)
        const shell = new Set(chunks.filter((chunk) => chunk.isEntry).flatMap((chunk) => [chunk.fileName, ...chunk.imports]))
        const modules = new Set<string>()
        const visit = (name: string) => {
          const chunk = chunks.find((candidate) => candidate.fileName === name)
          if (!chunk || shell.has(name) || modules.has(name)) return
          modules.add(name)
          chunk.imports.forEach(visit)
        }
        visit(landing.fileName)
        // The configured sign in client's id, so the stored session hint is that client's key (theme-init.js).
        const bootstrap = readFileSync(new URL(`./public${THEME_INIT}`, import.meta.url), 'utf8').replace('__COGNITO_CLIENT_ID__', clientId)
        const source = `${bootstrap}\n${routePreloadSource(
          HERO_ROUTE,
          [...modules].map((name) => `/${name}`),
          HERO_PICTURES.map((picture) => ({
            srcset: picture.widths.map((width) => `${url(picture.stem, width)} ${String(width)}w`).join(', '),
            sizes: picture.sizes,
            high: picture.highPriority,
          })),
        )}`
        const hash = createHash('sha256').update(source).digest('hex').slice(0, 8)
        fileName = `assets/boot-${hash}.js`
        this.emitFile({ type: 'asset', fileName, source })
      },
    },
    transformIndexHtml: {
      order: 'post',
      handler(html) {
        if (!fileName) return html
        const tag = `<script src="${THEME_INIT}"></script>`
        if (!html.includes(tag)) throw new Error(`The route preload expects the shell to load ${THEME_INIT} as ${tag}.`)
        return html.replace(tag, `<script src="/${fileName}"></script>`)
      },
    },
  }
}

/**
 * Serves the built site the way Amplify Hosting does (scripts/rewrites.ts, from the rules in
 * infra/hosting.tf), for vite preview and so for the end to end suite: the prerendered page
 * of each address, app.html under /app, and 404.html with status 404 for anything else.
 */
function amplifyPreview(): Plugin {
  return {
    name: 'phishai:amplify-preview',
    configurePreviewServer(server) {
      const out = resolve(server.config.root, server.config.build.outDir)
      const rules = readRewrites()
      const files = new Set(
        readdirSync(out, { recursive: true, withFileTypes: true })
          .filter((entry) => entry.isFile())
          .map((entry) => `/${relative(out, `${entry.parentPath}/${entry.name}`)}`),
      )
      server.middlewares.use((request, response, next) => {
        const path = decodeURIComponent(new URL(request.url ?? '/', 'http://localhost').pathname)
        const served = serve(rules, files, path)
        // A file served as itself is the static server's job (types, ranges, caching).
        if (served.file === path && served.status === 200) {
          next()
          return
        }
        if (served.status === 301 && served.location) {
          response.statusCode = 301
          // Amplify forwards the query string of a redirected request.
          response.setHeader('location', `${served.location}${new URL(request.url ?? '/', 'http://localhost').search}`)
          response.end()
          return
        }
        if (served.file === null) {
          response.statusCode = 404
          response.end('Not found')
          return
        }
        response.statusCode = served.status
        response.setHeader('content-type', served.file.endsWith('.html') ? 'text/html; charset=utf-8' : 'application/octet-stream')
        response.end(readFileSync(resolve(out, `.${served.file}`)))
      })
    },
  }
}

export default defineConfig({
  plugins: [react(), withoutTeams(), withoutSocialSignIn(), tailwindcss(), siteEnvironment(), routePreload(), prerenderSite(), amplifyPreview()],
  build: {
    // No source maps in the published site.
    sourcemap: false,
    // The landing art is always a file served from the site, however small, never inlined
    // into the bundle: art.test.tsx checks the URLs and the byte budgets per file.
    assetsInlineLimit: (file) => (file.includes('/src/features/landing/art/') ? false : undefined),
    // The polyfill fetches preloads with fetch(), which the CSP's connect-src
    // (API and Cognito only) blocks; every supported browser has modulepreload.
    modulePreload: { polyfill: false },
  },
})
