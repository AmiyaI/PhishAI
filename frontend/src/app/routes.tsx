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
import { RouteError } from './RouteError.tsx'

/*
 * Every page renders below an error element, so a page that throws (or a lazily loaded
 * page whose chunk is gone after a deploy) shows a branded page with a way to recover,
 * never a blank page or React Router's default error screen. The one inside each layout
 * keeps the site's header and footer; the one on each top level route catches a layout
 * that fails itself. main.tsx adds a boundary around everything else.
 */
export const routes: RouteObject[] = [
  {
    element: <SiteLayout />,
    errorElement: <RouteError standalone />,
    children: [
      {
        errorElement: <RouteError />,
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
    ],
  },
  {
    path: 'app',
    element: <ProtectedRoute />,
    errorElement: <RouteError standalone />,
    hydrateFallbackElement: <PageLoading label="Loading" />,
    children: [
      {
        element: <AppLayout />,
        children: [
          {
            errorElement: <RouteError />,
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
    ],
  },
]
