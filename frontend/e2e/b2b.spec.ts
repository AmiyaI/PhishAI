import { expect, test, type Page } from '@playwright/test'
import type { BrandWatchOverview, Certificate, OrgDetail, OrgMemberList, OrgSummary, Progression } from '../src/api/types.ts'
import { regularLearner } from '../src/test/progression.ts'
import { E2E_API_URL } from './env.ts'
import { expectAccessible, expectNoHorizontalOverflow, json, mockApi, problem, signIn } from './support.ts'

const ORG_ID = 'org-e2e-0001'
const CERT_ID = 'cert-e2e-0001'
const CREATED_AT = '2026-12-01T10:00:00.000Z'
const EXPIRES_AT = '2027-12-01T10:00:00.000Z'

const ORG_SUMMARY: OrgSummary = {
  id: ORG_ID,
  name: 'Acme Security',
  plan: 'business',
  seatLimit: 100,
  memberCount: 2,
  role: 'owner',
  createdAt: CREATED_AT,
}

const ORG_DETAIL: OrgDetail = {
  ...ORG_SUMMARY,
  ownerId: 'e2e-user-sub',
  subscriptionStatus: 'active',
  billingEnabled: false,
  brandWatchEnabled: true,
  brandWatchDomainsCount: 1,
}

const ORG_MEMBERS: OrgMemberList = {
  orgId: ORG_ID,
  seatLimit: 100,
  memberCount: 2,
  members: [
    {
      userId: 'e2e-user-sub',
      displayLabel: 'Dana Owner',
      role: 'owner',
      joinedAt: CREATED_AT,
      proficientModules: 3,
      requiredModules: 3,
      certificateActive: true,
      certificateExpiresAt: EXPIRES_AT,
      modules: [
        { module: 'email', score: 90, status: 'proficient', passMark: 80 },
        { module: 'voice', score: 85, status: 'proficient', passMark: 80 },
        { module: 'web', score: 88, status: 'proficient', passMark: 80 },
      ],
    },
    {
      userId: 'member-2',
      displayLabel: 'Alex Member',
      role: 'member',
      joinedAt: CREATED_AT,
      proficientModules: 1,
      requiredModules: 3,
      certificateActive: false,
      modules: [
        { module: 'email', score: 82, status: 'proficient', passMark: 80 },
        { module: 'voice', status: 'not_shown', passMark: 80 },
        { module: 'web', score: 65, status: 'in_progress', passMark: 80 },
      ],
    },
  ],
}

const BRAND_WATCH: BrandWatchOverview = {
  orgId: ORG_ID,
  plan: 'business',
  enabled: true,
  domains: ['acme.example'],
  alerts: [
    {
      id: 'bw-e2e-0001',
      monitoredDomain: 'acme.example',
      candidateDomain: 'acme-verify.example',
      reason: 'Contains monitored brand label with an extra lure word.',
      matchKind: 'combo',
      detectedAt: CREATED_AT,
      note: 'Suspicion, not proof. Confirm ownership independently.',
    },
  ],
  lastScanAt: CREATED_AT,
  statement: 'Lookalike domains from public certificate transparency logs. A match is suspicion, not proof.',
}

const CERTIFICATE: Certificate = {
  certificateId: CERT_ID,
  recipientLabel: 'Private Label',
  issuedAt: CREATED_AT,
  expiresAt: EXPIRES_AT,
  status: 'active',
  passMark: 80,
  rulesVersion: 1,
  modules: [
    { module: 'email', name: 'Email', score: 90, status: 'proficient' },
    { module: 'voice', name: 'Phone calls', score: 85, status: 'proficient' },
    { module: 'web', name: 'Sign-in pages', score: 88, status: 'proficient' },
  ],
  statement: 'This completion certificate records practice recognition scores only. It is not a certification.',
}

const PROFICIENT_PROGRESSION: Progression = {
  ...regularLearner,
  modules: regularLearner.modules.map((mod) => ({ ...mod, score: 88, status: 'proficient' })),
}

async function mockB2B(page: Page) {
  await page.route(`${E2E_API_URL}/v1/orgs`, (route) => json(route, { orgs: [ORG_SUMMARY] }))
  await page.route(`${E2E_API_URL}/v1/orgs/${ORG_ID}`, (route) => json(route, ORG_DETAIL))
  await page.route(`${E2E_API_URL}/v1/orgs/${ORG_ID}/members`, (route) => json(route, ORG_MEMBERS))
  await page.route(`${E2E_API_URL}/v1/orgs/${ORG_ID}/brand-watch/alerts`, (route) => json(route, BRAND_WATCH))
  await page.route(`${E2E_API_URL}/v1/certificates`, (route) => json(route, { certificates: [CERTIFICATE] }))
  await page.route(`${E2E_API_URL}/v1/certificates/verify/${CERT_ID}`, (route) =>
    json(route, {
      certificateId: CERT_ID,
      valid: true,
      status: 'active',
      issuedAt: CREATED_AT,
      expiresAt: EXPIRES_AT,
      passMark: 80,
      rulesVersion: 1,
      modules: CERTIFICATE.modules,
      statement: CERTIFICATE.statement,
    }),
  )
  await page.route(`${E2E_API_URL}/v1/certificates/verify/cert-missing-0001`, (route) => problem(route, 404, 'not_found'))
}

test('public teams pricing page is accessible with no overflow', async ({ page }) => {
  await mockApi(page)
  await page.goto('/teams')
  await expect(page.getByRole('heading', { level: 1, name: 'Train your team to recognize phishing' })).toBeVisible()
  await expectNoHorizontalOverflow(page)
  await expectAccessible(page)
})

test('public zero-PII certificate verification page is accessible with no overflow', async ({ page }) => {
  await mockApi(page)
  await mockB2B(page)
  await page.goto(`/verify/${CERT_ID}`)
  await expect(page.getByRole('heading', { level: 2, name: 'Active certificate' })).toBeVisible()
  await expect(page.getByText('Private Label')).toHaveCount(0)
  await expectNoHorizontalOverflow(page)
  await expectAccessible(page)
})

test('Team Mode dashboard renders seats, members and Brand Watch accessibly', async ({ page }) => {
  await mockApi(page)
  await mockB2B(page)
  await signIn(page)
  await page.goto('/app/teams')
  await expect(page.getByRole('heading', { level: 2, name: 'Acme Security' })).toBeVisible()
  await expect(page.getByText('2 of 100 seats used')).toBeVisible()
  await expect(page.getByText('acme-verify.example')).toBeVisible()
  await expectNoHorizontalOverflow(page)
  await expectAccessible(page)
})

test('Certificates page shows eligibility and issued certificate accessibly', async ({ page }) => {
  await mockApi(page, {
    progression: (route) => json(route, PROFICIENT_PROGRESSION),
  })
  await mockB2B(page)
  await signIn(page)
  await page.goto('/app/certificates')
  await expect(page.getByText('Eligible to issue')).toBeVisible()
  await expect(page.getByText('Private Label')).toBeVisible()
  await expectNoHorizontalOverflow(page)
  await expectAccessible(page)
})
