import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import type {
  BrandWatchOverview,
  Certificate,
  OrgDetail,
  OrgInvite,
  OrgMemberList,
  OrgSummary,
  Progression,
} from '../../api/types.ts'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL } from '../../test/fixtures.ts'
import { regularLearner } from '../../test/progression.ts'
import { renderApp } from '../../test/render.tsx'
import { problem, server } from '../../test/server.ts'

const ORG_ID = 'org-test-0001'
const CERT_ID = 'cert-test-0001'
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
  ownerId: 'user-owner-1',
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
      userId: 'user-owner-1',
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
      userId: 'user-member-2',
      displayLabel: 'Alex Member',
      role: 'member',
      joinedAt: CREATED_AT,
      proficientModules: 1,
      requiredModules: 3,
      certificateActive: false,
      modules: [
        { module: 'email', score: 84, status: 'proficient', passMark: 80 },
        { module: 'voice', status: 'not_shown', passMark: 80 },
        { module: 'web', score: 62, status: 'in_progress', passMark: 80 },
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
      id: 'bw-alert-0001',
      monitoredDomain: 'acme.example',
      candidateDomain: 'acme-login.example',
      reason: 'Contains monitored domain label with extra lure word.',
      matchKind: 'combo',
      detectedAt: CREATED_AT,
      note: 'Suspicion, not proof. Verify ownership before taking action.',
    },
  ],
  lastScanAt: CREATED_AT,
  statement: 'Lookalike candidates from public certificate transparency logs. A match is suspicion, not proof.',
}

const INVITE: OrgInvite = {
  code: 'inv_1234567890abcdef1234',
  invitePath: '/app/teams?invite=inv_1234567890abcdef1234',
  expiresAt: '2026-12-08T10:00:00.000Z',
  maxUses: 10,
  usedCount: 0,
}

const CERTIFICATE: Certificate = {
  certificateId: CERT_ID,
  recipientLabel: 'Private Learner Label',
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

function proficientProgression(): Progression {
  return {
    ...regularLearner,
    modules: regularLearner.modules.map((mod) => ({
      ...mod,
      score: 88,
      status: 'proficient',
    })),
  }
}

describe('B2B pages', () => {
  it('renders public Teams pricing without invented prices or click-rate claims', async () => {
    renderApp('/teams')
    expect(await screen.findByRole('heading', { level: 1, name: 'Train your team to recognize phishing' })).toBeInTheDocument()
    const plans = within(screen.getByRole('region', { name: 'Plans' }))
    expect(plans.getByRole('heading', { level: 2, name: 'Free' })).toBeInTheDocument()
    expect(plans.getByRole('heading', { level: 2, name: 'Pro' })).toBeInTheDocument()
    expect(plans.getByRole('heading', { level: 2, name: 'Team' })).toBeInTheDocument()
    expect(plans.getByRole('heading', { level: 2, name: 'Business' })).toBeInTheDocument()
    expect(screen.getAllByText('Set at checkout')).toHaveLength(3)
    expect(document.body.textContent).not.toMatch(/\$\d+/)
    expect(screen.getByRole('link', { name: 'Verify a certificate' })).toHaveAttribute('href', '/verify')
  })

  it('manages an organization, creates copyable invites, exports CSV and shows Brand Watch alerts', async () => {
    const user = userEvent.setup()
    let acceptSeen = ''
    let scanCalled = false
    const createObjectUrl = vi.fn(() => 'blob:mock')
    const revokeObjectUrl = vi.fn()
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: createObjectUrl, revokeObjectURL: revokeObjectUrl }))
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

    server.use(
      http.get(`${API_URL}/v1/orgs`, () => HttpResponse.json({ orgs: [ORG_SUMMARY] })),
      http.get(`${API_URL}/v1/orgs/${ORG_ID}`, () => HttpResponse.json(ORG_DETAIL)),
      http.get(`${API_URL}/v1/orgs/${ORG_ID}/members`, () => HttpResponse.json(ORG_MEMBERS)),
      http.get(`${API_URL}/v1/orgs/${ORG_ID}/brand-watch/alerts`, () => HttpResponse.json(BRAND_WATCH)),
      http.post(`${API_URL}/v1/orgs/${ORG_ID}/invites`, () => HttpResponse.json(INVITE, { status: 201 })),
      http.get(`${API_URL}/v1/orgs/${ORG_ID}/compliance-report`, ({ request }) => {
        acceptSeen = request.headers.get('accept') ?? ''
        return new HttpResponse('member,role\nDana Owner,owner\n', {
          status: 200,
          headers: { 'content-type': 'text/csv; charset=utf-8' },
        })
      }),
      http.post(`${API_URL}/v1/orgs/${ORG_ID}/brand-watch/scan`, () => {
        scanCalled = true
        return HttpResponse.json(BRAND_WATCH)
      }),
    )

    try {
      renderApp('/app/teams', { auth: createFakeAuth({ signedIn: true }) })
      expect(await screen.findByRole('heading', { level: 2, name: 'Acme Security' })).toBeInTheDocument()
      expect(screen.getByText('2 of 100 seats used')).toBeInTheDocument()
      expect(screen.getByText('Billing is disabled in this environment until Stripe keys are configured.')).toBeInTheDocument()
      expect(await screen.findByText('Dana Owner')).toBeInTheDocument()
      expect(screen.getByText('Alex Member')).toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Create invite link' }))
      expect(await screen.findByText(`Code: ${INVITE.code}`)).toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Export CSV' }))
      await waitFor(() => {
        expect(acceptSeen).toBe('text/csv')
        expect(anchorClick).toHaveBeenCalled()
      })

      expect(await screen.findByText('acme-login.example')).toBeInTheDocument()
      expect(screen.getByText(/Suspicion, not proof/)).toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Run scan' }))
      await waitFor(() => {
        expect(scanCalled).toBe(true)
      })
    } finally {
      anchorClick.mockRestore()
      vi.unstubAllGlobals()
    }
  })

  it('shows empty state and submits org creation on Team Mode', async () => {
    const user = userEvent.setup()
    let orgs: OrgSummary[] = []
    server.use(
      http.get(`${API_URL}/v1/orgs`, () => HttpResponse.json({ orgs })),
      http.post(`${API_URL}/v1/orgs`, async ({ request }) => {
        const body = (await request.json()) as { name: string }
        orgs = [{ ...ORG_SUMMARY, name: body.name, plan: 'free', seatLimit: 5, memberCount: 1 }]
        return HttpResponse.json({ ...ORG_DETAIL, name: body.name, plan: 'free', seatLimit: 5, memberCount: 1 }, { status: 201 })
      }),
      http.get(`${API_URL}/v1/orgs/${ORG_ID}`, () => HttpResponse.json(ORG_DETAIL)),
      http.get(`${API_URL}/v1/orgs/${ORG_ID}/members`, () => HttpResponse.json(ORG_MEMBERS)),
      http.get(`${API_URL}/v1/orgs/${ORG_ID}/brand-watch/alerts`, () => HttpResponse.json(BRAND_WATCH)),
    )

    renderApp('/app/teams', { auth: createFakeAuth({ signedIn: true }) })
    expect(await screen.findByRole('heading', { level: 2, name: 'No organizations yet' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('Organization name'), 'Northwind Training')
    await user.click(screen.getByRole('button', { name: 'Create organization' }))
    expect(await screen.findByRole('heading', { level: 2, name: 'Acme Security' })).toBeInTheDocument()
  })

  it('issues and lists a 12 month completion certificate when all modules are proficient', async () => {
    const user = userEvent.setup()
    let issued: Certificate[] = []
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json(proficientProgression())),
      http.get(`${API_URL}/v1/certificates`, () => HttpResponse.json({ certificates: issued })),
      http.post(`${API_URL}/v1/certificates`, () => {
        issued = [CERTIFICATE]
        return HttpResponse.json(CERTIFICATE, { status: 201 })
      }),
    )

    renderApp('/app/certificates', { auth: createFakeAuth({ signedIn: true }) })
    expect(await screen.findByText('Eligible to issue')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Optional display label (visible only to you)'), 'Private Learner Label')
    await user.click(screen.getByRole('button', { name: 'Issue certificate' }))
    expect(await screen.findByText('Private Learner Label')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open verification page' })).toHaveAttribute('href', `/verify/${CERT_ID}`)
  })

  it('verifies a certificate publicly with zero PII and handles missing IDs', async () => {
    server.use(
      http.get(`${API_URL}/v1/certificates/verify/${CERT_ID}`, () =>
        HttpResponse.json({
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
      ),
      http.get(`${API_URL}/v1/certificates/verify/cert-missing-0001`, () => problem(404, 'not_found')),
    )

    renderApp(`/verify/${CERT_ID}`)
    expect(await screen.findByRole('heading', { level: 2, name: 'Active certificate' })).toBeInTheDocument()
    expect(screen.getByText('90')).toBeInTheDocument()
    expect(screen.queryByText('Private Learner Label')).not.toBeInTheDocument()

    renderApp('/verify/cert-missing-0001')
    expect(await screen.findByText('No certificate was found for that ID.')).toBeInTheDocument()
  })
})
