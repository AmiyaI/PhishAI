import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { ApiProvider } from '../api/ApiProvider.tsx'
import { AuthProvider } from '../auth/AuthProvider.tsx'
import type { AuthService } from '../auth/service.ts'
import { ThemeProvider } from '../theme/theme.tsx'

type Props = {
  apiUrl: string
  /** Null when Cognito is not configured. */
  auth: AuthService | null
  queryClient: QueryClient
  children: ReactNode
}

export function AppProviders({ apiUrl, auth, queryClient, children }: Props) {
  return (
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <AuthProvider service={auth}>
          <ApiProvider baseUrl={apiUrl}>{children}</ApiProvider>
        </AuthProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}
