// The build's render of the public pages (scripts/prerender.ts builds this file for Node and
// calls it once per page). It renders the same route tree and providers as src/main.tsx, to
// HTML, so a crawler that runs no script gets the page, and a visitor reads it until the app replaces it (src/main.tsx).
import { prerender } from 'react-dom/static'
import { createStaticHandler, createStaticRouter, StaticRouterProvider } from 'react-router'
import { AppProviders } from '../app/AppProviders.tsx'
import { AppReady } from '../app/AppReady.tsx'
import { createQueryClient } from '../app/queryClient.ts'
import { routes } from '../app/routes.tsx'
import { teamFeature } from '../features/team/feature.ts'
import { socialFeature } from '../features/social/feature.tsx'
import { socialProviders, type AppConfig } from '../config/env.ts'
import type { AuthService } from '../auth/service.ts'
import { knownStyles } from '../site/styleClass.ts'

/**
 * Stands in for the sign in service: every call waits forever, so the pages show what a
 * browser shows before the session is read (the build's HTML is a first paint, never a
 * signed in view). Nothing runs on the server anyway: effects do not.
 */
function pendingAuth(): AuthService {
  const never = <T,>() => new Promise<T>(() => undefined)
  return {
    getCurrentUser: never,
    signIn: never,
    signUp: never,
    confirmSignUp: never,
    resendSignUpCode: never,
    resetPassword: never,
    confirmResetPassword: never,
    signOut: never,
    getAccessToken: never,
    signInWithProvider: never,
    completeSignInRedirect: never,
  }
}

const handler = createStaticHandler(routes)

/** The per element styles the render asked for (src/site/styleClass.ts), which the build writes as a stylesheet. */
export function renderedStyles(): ReadonlyMap<string, string> {
  return knownStyles
}

async function readAll(stream: ReadableStream<Uint8Array>): Promise<string> {
  const decoder = new TextDecoder()
  let html = ''
  for await (const chunk of stream) html += decoder.decode(chunk, { stream: true })
  return html + decoder.decode()
}

/** The HTML inside #root for a public page, with every lazily loaded section included. */
export async function renderPage(path: string, config: AppConfig): Promise<string> {
  const context = await handler.query(new Request(new URL(path, config.siteUrl)))
  if (context instanceof Response) throw new Error(`${path} redirects (${String(context.status)}); only pages that render are prerendered.`)
  const router = createStaticRouter(handler.dataRoutes, context)
  const providers = socialProviders(config.auth)
  const failures: unknown[] = []
  const { prelude } = await prerender(
    // The same siblings as the app's root (src/main.tsx): a component that renders nothing beside the providers changes the ids
    // React derives from the tree's shape, so the build's tree has it too.
    <>
      <AppReady />
      <AppProviders
        apiUrl={config.apiUrl}
        siteUrl={config.siteUrl}
        environment={config.environment}
        signupMode={config.signupMode}
        team={config.teamMode ? teamFeature : null}
        social={providers.length > 0 ? socialFeature(providers) : null}
        auth={config.auth ? pendingAuth() : null}
        queryClient={createQueryClient({ retry: false })}
      >
        {/* No inline script: the app reads nothing from the page; it replaces it. */}
        <StaticRouterProvider router={router} context={context} hydrate={false} />
      </AppProviders>
    </>,
    // A section that fails to render would be left to the browser to render: fail the build instead.
    // Never split a section out of the page into a hidden block finished by an inline script (the policy allows none).
    { progressiveChunkSize: Infinity, onError: (error) => void failures.push(error) },
  )
  if (failures.length > 0) throw new Error(`Rendering ${path} failed.`, { cause: failures[0] })
  return readAll(prelude)
}
