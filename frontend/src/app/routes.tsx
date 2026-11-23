import { Navigate, type RouteObject } from 'react-router'
import { ConfirmPage } from '../features/auth/ConfirmPage.tsx'
import { ForgotPasswordPage } from '../features/auth/ForgotPasswordPage.tsx'
import { SignInPage } from '../features/auth/SignInPage.tsx'
import { SignUpPage } from '../features/auth/SignUpPage.tsx'
import { LandingPage } from '../features/landing/LandingPage.tsx'
import { privacy, terms } from '../features/legal/content.ts'
import { LegalPage } from '../features/legal/LegalPage.tsx'
import { NotFoundPage } from '../features/notfound/NotFoundPage.tsx'
import { AppLayout } from '../layout/AppLayout.tsx'
import { SiteLayout } from '../layout/SiteLayout.tsx'
import { PageLoading } from '../routing/PageLoading.tsx'
import { ProtectedRoute } from '../routing/ProtectedRoute.tsx'

export const routes: RouteObject[] = [
  {
    element: <SiteLayout />,
    children: [
      { index: true, element: <LandingPage /> },
      { path: 'sign-in', element: <SignInPage /> },
      { path: 'sign-up', element: <SignUpPage /> },
      { path: 'confirm', element: <ConfirmPage /> },
      { path: 'forgot-password', element: <ForgotPasswordPage /> },
      { path: 'privacy', element: <LegalPage document={privacy} /> },
      { path: 'terms', element: <LegalPage document={terms} /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
  {
    path: 'app',
    element: <ProtectedRoute />,
    hydrateFallbackElement: <PageLoading label="Loading" />,
    children: [
      {
        element: <AppLayout />,
        children: [
          { index: true, element: <Navigate to="train" replace /> },
          // Signed in pages load on demand, so the landing page stays small.
          { path: 'train', lazy: async () => ({ Component: (await import('../features/train/TrainPage.tsx')).TrainPage }) },
          {
            path: 'analyze',
            lazy: async () => ({ Component: (await import('../features/analyze/AnalyzePage.tsx')).AnalyzePage }),
          },
          {
            path: 'progress',
            lazy: async () => ({ Component: (await import('../features/progress/ProgressPage.tsx')).ProgressPage }),
          },
        ],
      },
    ],
  },
]
