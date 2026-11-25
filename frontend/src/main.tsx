import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { AppErrorBoundary } from './app/AppErrorBoundary.tsx'
import { installChunkReload } from './app/chunkReload.ts'
import { AppProviders } from './app/AppProviders.tsx'
import { ConfigErrorScreen } from './app/ConfigErrorScreen.tsx'
import { createQueryClient } from './app/queryClient.ts'
import { routes } from './app/routes.tsx'
import { lazyAuthService } from './auth/lazyAuth.ts'
import { ConfigError, parseEnv, socialProviders, type AppConfig } from './config/env.ts'
import './styles/index.css'

installChunkReload()

const container = document.getElementById('root')
if (!container) throw new Error('index.html is missing the #root element.')
const root = createRoot(container)

let config: AppConfig | null = null
try {
  config = parseEnv(import.meta.env)
} catch (error) {
  if (!(error instanceof ConfigError)) throw error
  // Fail closed: show what is misconfigured instead of running half configured.
  console.error(error)
  root.render(<ConfigErrorScreen message={error.message} />)
}

if (config) {
  // Amplify is only downloaded when accounts are configured, and never before the first
  // render: the first session read fetches it (lazyAuth.ts), while public pages paint.
  const authConfig = config.auth
  // The social providers are known before Amplify loads, so the sign in pages show their
  // buttons on first paint. An invalid social configuration offers none (env.ts).
  const auth = authConfig
    ? lazyAuthService(async () => (await import('./auth/amplify.ts')).createAmplifyAuth(authConfig), socialProviders(authConfig))
    : null
  const router = createBrowserRouter(routes)
  root.render(
    <StrictMode>
      <AppErrorBoundary>
        <AppProviders
          apiUrl={config.apiUrl}
          siteUrl={config.siteUrl}
          auth={auth}
          queryClient={createQueryClient()}
        >
          <RouterProvider router={router} />
        </AppProviders>
      </AppErrorBoundary>
    </StrictMode>,
  )
}
