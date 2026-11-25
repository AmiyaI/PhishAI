import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { ApiProvider } from '../api/ApiProvider.tsx'
import { AuthProvider } from '../auth/AuthProvider.tsx'
import type { AuthService } from '../auth/service.ts'
import type { SignupMode } from '../config/env.ts'
import { SignupModeProvider } from '../site/signupMode.ts'
import { SiteUrlContext } from '../site/siteUrl.ts'
import { MotionProvider } from '../motion/MotionProvider.tsx'
import { ThemeProvider } from '../theme/theme.tsx'

type Props = {
  apiUrl: string
  siteUrl: string
  /** The environment's sign up mode as built (VITE_SIGNUP_MODE); the servers' answers update it. */
  signupMode: SignupMode
  /** Null when Cognito is not configured. */
  auth: AuthService | null
  queryClient: QueryClient
  children: ReactNode
}

export function AppProviders({ apiUrl, siteUrl, signupMode, auth, queryClient, children }: Props) {
  return (
    <SiteUrlContext value={siteUrl}>
    <SignupModeProvider build={signupMode}>
    <ThemeProvider>
      <MotionProvider>
        <QueryClientProvider client={queryClient}>
          <AuthProvider service={auth}>
            <ApiProvider baseUrl={apiUrl}>{children}</ApiProvider>
          </AuthProvider>
        </QueryClientProvider>
      </MotionProvider>
    </ThemeProvider>
    </SignupModeProvider>
    </SiteUrlContext>
  )
}
