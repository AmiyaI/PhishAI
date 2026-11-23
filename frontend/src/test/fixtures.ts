// Contract shaped sample data for tests. Brands are invented and every domain is
// reserved for documentation (example.*, .test), matching docs/architecture.md.
import type {
  Analysis,
  AttemptResult,
  EmailScenario,
  GatewayError,
  Organization,
  Problem,
  ProblemCode,
  Progress,
  Scenario,
  ScenarioType,
  VoiceContent,
  VoiceScenario,
  WebScenario,
} from '../api/types.ts'
import { problemType } from '../api/types.ts'

export const API_URL = 'https://api.phishai.test'
export const SITE_URL = 'https://phishai.test'

/**
 * The invented companies, shaped like the API's organization. Invented brands have no
 * logo, so their views show the name as a wordmark; tests that need a drawn logo use a
 * real organization from backend/tests/fixtures/organizations.json.
 */
export const northwind: Organization = { id: 'northwind', name: 'Northwind Bank', logo: null, color: '#1A5F9E' }
export const contoso: Organization = { id: 'contoso', name: 'Contoso Payroll', logo: null, color: '#0F6CBD' }

export const emailScenario: EmailScenario = {
  id: 'demo-email-0001',
  type: 'email',
  difficulty: 2,
  organization: northwind,
  content: {
    fromName: 'Northwind Bank Security',
    fromAddress: 'alerts@northwind-bank-secure.example',
    subject: 'Unusual sign in attempt blocked',
    body: 'We blocked a sign in attempt from a new device.\nConfirm your details within 24 hours or your account will be suspended.',
    linkText: 'Confirm my account',
    linkUrl: 'http://northwind-bank.example.verify-session.test/login',
  },
}

const callContent: VoiceContent = {
  callerId: '+1 555 0100',
  claimedIdentity: 'Fraud team, Northwind Bank',
  transcript: 'Hi, this is Dana from the Northwind fraud team. To stop the transfer I need the six digit code we just texted you.',
}

/** A call scenario. Generated calls fetch audio separately; a demo call may ship with an audioUrl. */
export function callScenario(id: string, audioUrl?: string): VoiceScenario {
  return {
    id,
    type: 'voice',
    difficulty: 2,
    organization: northwind,
    content: audioUrl === undefined ? callContent : { ...callContent, audioUrl },
  }
}

/** A demo call without audio (the shipped demo pool has recordings; see SHIPPED_DEMO_AUDIO_URL). */
export const voiceScenario: VoiceScenario = callScenario('demo-voice-0001')

/** Where a scenario's own audioUrl points in tests: an https host that is not the site. */
export const SHIPPED_AUDIO_URL = 'https://audio.phishai.test/demo/voice-1.mp3'

/** Where the real demo recordings are served: this site, under /voiceovers. */
export const SHIPPED_DEMO_AUDIO_URL = '/voiceovers/demo-voice-01.mp3'

/** What POST /v1/scenarios/{id}/audio returns in tests. */
export const scenarioAudio = { url: 'https://audio.phishai.test/clip.mp3', expiresInSeconds: 300 }

export const webScenario: WebScenario = {
  id: 'demo-web-0001',
  type: 'web',
  difficulty: 3,
  organization: contoso,
  content: {
    url: 'https://login.contoso-payroll.example.help/session',
    pageTitle: 'Contoso Payroll sign in',
    brandName: 'Contoso Payroll',
    formFields: ['Work email', 'Password'],
    submitLabel: 'Sign in',
    notice: 'Your session expired. Sign in again to view your payslip.',
  },
}

const FIRST_SCENARIO: Record<ScenarioType, Scenario> = {
  email: emailScenario,
  voice: voiceScenario,
  web: webScenario,
}

/** Five demo scenarios per channel, the first one detailed above. */
export function demoScenarios(type: ScenarioType): Scenario[] {
  const first = FIRST_SCENARIO[type]
  return [1, 2, 3, 4, 5].map((n) => (n === 1 ? first : { ...first, id: `demo-${type}-000${n}` }))
}

export const phishingResult: AttemptResult = {
  verdict: 'phishing',
  correct: true,
  answer: 'phishing',
  redFlags: [
    { category: 'lookalike_domain', evidence: 'northwind-bank-secure.example' },
    { category: 'urgency_or_threat', evidence: 'within 24 hours or your account will be suspended' },
  ],
  explanation: 'The sender domain is not the bank and the message threatens suspension to rush you.',
}

export const missedResult: AttemptResult = {
  verdict: 'legitimate',
  correct: false,
  answer: 'phishing',
  redFlags: [{ category: 'credential_request', evidence: 'six digit code' }],
  explanation: 'A real fraud team never asks you to read back a one time code.',
}

export const legitimateResult: AttemptResult = {
  verdict: 'legitimate',
  correct: true,
  answer: 'legitimate',
  redFlags: [],
  explanation: 'The address matches the company and nothing asks for your password.',
}

export const progress: Progress = {
  totalAttempts: 23,
  correctAttempts: 17,
  currentStreak: 4,
  byType: {
    email: { attempts: 11, correct: 9, difficulty: 3 },
    voice: { attempts: 7, correct: 4, difficulty: 2 },
    web: { attempts: 5, correct: 4, difficulty: 2 },
  },
  weakestIndicators: [
    { category: 'lookalike_domain', missed: 4, seen: 9 },
    { category: 'credential_request', missed: 2, seen: 6 },
  ],
  recent: [
    { scenarioId: 'gen-email-8f2a', type: 'email', correct: true, attemptedAt: '2026-11-22T18:04:11Z' },
    { scenarioId: 'gen-voice-41c9', type: 'voice', correct: false, attemptedAt: '2026-11-21T09:37:52Z' },
  ],
}

export const emptyProgress: Progress = {
  totalAttempts: 0,
  correctAttempts: 0,
  currentStreak: 0,
  byType: {
    email: { attempts: 0, correct: 0, difficulty: 1 },
    voice: { attempts: 0, correct: 0, difficulty: 1 },
    web: { attempts: 0, correct: 0, difficulty: 1 },
  },
  weakestIndicators: [],
  recent: [],
}

export const analysis: Analysis = {
  verdict: 'likely_phishing',
  confidence: 'high',
  summary: 'The message impersonates a payroll provider and asks you to sign in through a lookalike link.',
  indicators: [
    { category: 'lookalike_domain', evidence: 'contoso-payroll.example.help', severity: 'high' },
    { category: 'urgency_or_threat', evidence: 'today only', severity: 'medium' },
  ],
  recommendedActions: ['Do not click the link.', 'Report the message to your IT team.'],
}

const PROBLEM_TITLES: Record<ProblemCode, string> = {
  validation_error: 'Invalid request',
  unauthenticated: 'Not signed in',
  not_found: 'Not found',
  conflict: 'Conflict',
  content_blocked: 'Content blocked',
  quota_exceeded: 'Daily limit reached',
  upstream_error: 'Upstream service failed',
  internal_error: 'Internal error',
  service_unavailable: 'Service Unavailable',
}

/** The limit a quota refusal names when a test does not say: the learner's own model calls. */
export const DEFAULT_QUOTA: NonNullable<Problem['quota']> = { kind: 'model', scope: 'user' }

/** An RFC 9457 body exactly as the backend writes it: quota_exceeded always names its limit. */
export function problemBody(
  status: number,
  code: ProblemCode,
  extra: Pick<Partial<Problem>, 'detail' | 'requestId' | 'quota'> = {},
): Problem {
  const quota = code === 'quota_exceeded' ? { quota: DEFAULT_QUOTA } : {}
  return { type: problemType(code), title: PROBLEM_TITLES[code], status, code, ...quota, ...extra }
}

/** A body API Gateway writes itself (401 from the authorizer, 429 throttling, 5xx integration failures). */
export function gatewayBody(message: string): GatewayError {
  return { message }
}

/** Retry-After for quota responses in tests: 3 hours and 12 minutes. */
export const QUOTA_RETRY_AFTER_SECONDS = 3 * 3600 + 12 * 60

/** Retry-After for service_unavailable responses in tests, as the backend sends it. */
export const BUSY_RETRY_AFTER_SECONDS = 2
