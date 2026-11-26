import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { ApiProvider } from '../api/ApiProvider.tsx'
import { AuthProvider } from '../auth/AuthProvider.tsx'
import type { AuthService } from '../auth/service.ts'
import { EnvironmentContext } from '../config/environmentContext.ts'
import type { EnvironmentConfig } from '../config/env.ts'
import { SiteUrlContext } from '../site/siteUrl.ts'
import { MotionProvider } from '../motion/MotionProvider.tsx'
import { ThemeProvider } from '../theme/theme.tsx'

type Props = {
  apiUrl: string
  siteUrl: string
  /** Which deployment this build is; anything but production shows a badge in the header. */
  environment: EnvironmentConfig
  /** Null when Cognito is not configured. */
  auth: AuthService | null
  queryClient: QueryClient
  children: ReactNode
}

export function AppProviders({ apiUrl, siteUrl, environment, auth, queryClient, children }: Props) {
  return (
    <EnvironmentContext value={environment}>
    <SiteUrlContext value={siteUrl}>
    <ThemeProvider>
      <MotionProvider>
        <QueryClientProvider client={queryClient}>
          <AuthProvider service={auth}>
            <ApiProvider baseUrl={apiUrl}>{children}</ApiProvider>
          </AuthProvider>
        </QueryClientProvider>
      </MotionProvider>
    </ThemeProvider>
    </SiteUrlContext>
    </EnvironmentContext>
  )
}
