// Contract shaped sample data for tests. Brands are invented and every domain is
// reserved for documentation (example.*, .test), matching docs/architecture.md.
import type { Analysis, AttemptResult, Progress, Scenario, ScenarioType, VoiceContent } from '../api/types.ts'

export const API_URL = 'https://api.phishai.test'

export const emailScenario: Scenario = {
  id: 'demo-email-0001',
  type: 'email',
  difficulty: 2,
  content: {
    kind: 'EmailContent',
    fromName: 'Northwind Bank Security',
    fromAddress: 'alerts@northwind-bank-secure.example',
    subject: 'Unusual sign in attempt blocked',
    body: 'We blocked a sign in attempt from a new device.\nConfirm your details within 24 hours or your account will be suspended.',
    linkText: 'Confirm my account',
    linkUrl: 'http://northwind-bank.example.verify-session.test/login',
  },
}

const callContent: VoiceContent = {
  kind: 'VoiceContent',
  callerId: '+1 555 0100',
  claimedIdentity: 'Fraud team, Northwind Bank',
  transcript: 'Hi, this is Dana from the Northwind fraud team. To stop the transfer I need the six digit code we just texted you.',
}

/** A call scenario; demo calls ship with audio, generated ones fetch it separately. */
export function callScenario(id: string, audioUrl?: string): Scenario {
  return {
    id,
    type: 'voice',
    difficulty: 2,
    content: audioUrl === undefined ? callContent : { ...callContent, audioUrl },
  }
}

export const voiceScenario: Scenario = callScenario('demo-voice-0001', '/voiceovers/voice-1.mp3')

export const webScenario: Scenario = {
  id: 'demo-web-0001',
  type: 'web',
  difficulty: 3,
  content: {
    kind: 'WebContent',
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
  correct: true,
  answer: 'phishing',
  redFlags: [
    { category: 'lookalike_domain', evidence: 'northwind-bank-secure.example' },
    { category: 'urgency_or_threat', evidence: 'within 24 hours or your account will be suspended' },
  ],
  explanation: 'The sender domain is not the bank and the message threatens suspension to rush you.',
}

export const missedResult: AttemptResult = {
  correct: false,
  answer: 'phishing',
  redFlags: [{ category: 'credential_request', evidence: 'six digit code' }],
  explanation: 'A real fraud team never asks you to read back a one time code.',
}

export const legitimateResult: AttemptResult = {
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
