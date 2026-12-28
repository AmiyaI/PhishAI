import type { RouteObject } from 'react-router'
import type { TeamFeature } from '../../site/teamFeature.ts'
import { TEAM_FIRM_PAGE, TEAM_PICTURE_NOTE, TEAM_TERMS } from './firmPage.ts'
import { HomeCard } from './HomeCard.tsx'
import { JOIN_PATH, pendingInvitation } from './invitationLink.ts'
import { TEAM_PRIVACY } from './privacy.ts'

/**
 * The one door from the site into team mode: main.tsx and the build's render import this only
 * where the environment has teams, so a build without them holds none of this folder.
 */
const routes: RouteObject[] = [
  { path: JOIN_PATH.slice('/app/'.length), lazy: async () => ({ Component: (await import('./JoinPage.tsx')).JoinPage }) },
  {
    path: 'team',
    lazy: async () => ({ Component: (await import('./TeamLayout.tsx')).TeamLayout }),
    children: [
      { index: true, lazy: async () => ({ Component: (await import('./TeamHomePage.tsx')).TeamHomePage }) },
      { path: 'record', lazy: async () => ({ Component: (await import('./RecordPage.tsx')).MyRecordPage }) },
      {
        lazy: async () => ({ Component: (await import('./TeamLayout.tsx')).ManagerPages }),
        children: [
          { path: 'people', lazy: async () => ({ Component: (await import('./PeoplePage.tsx')).PeoplePage }) },
          { path: 'training', lazy: async () => ({ Component: (await import('./TrainingPage.tsx')).TrainingPage }) },
          { path: 'invitations', lazy: async () => ({ Component: (await import('./InvitationsPage.tsx')).InvitationsPage }) },
          { path: 'activity', lazy: async () => ({ Component: (await import('./ActivityPage.tsx')).ActivityPage }) },
          { path: 'report', lazy: async () => ({ Component: (await import('./ReportPage.tsx')).ReportPage }) },
          { path: 'report/:memberId', lazy: async () => ({ Component: (await import('./RecordPage.tsx')).MemberRecordPage }) },
        ],
      },
      {
        lazy: async () => ({ Component: (await import('./TeamLayout.tsx')).OwnerPages }),
        children: [{ path: 'settings', lazy: async () => ({ Component: (await import('./SettingsPage.tsx')).SettingsPage }) }],
      },
    ],
  },
]

export const teamFeature: TeamFeature = {
  routes,
  navItem: { label: 'Team', to: '/app/team', alsoCurrentOn: ['/app/team', JOIN_PATH] },
  HomeCard,
  signInDescription: (from) => (from === JOIN_PATH ? 'You are invited to a team. Sign in, or create an account first, to see who runs it and what they would see.' : null),
  waitingPath: () => (pendingInvitation() === null ? null : JOIN_PATH),
  privacySection: TEAM_PRIVACY,
  termsSection: TEAM_TERMS,
  firmPage: TEAM_FIRM_PAGE,
  pictureNote: TEAM_PICTURE_NOTE,
}
