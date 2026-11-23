import type { AnalysisKind, IndicatorCategory, ScenarioType } from '../api/types.ts'

export const INDICATOR_LABELS: Record<IndicatorCategory, string> = {
  lookalike_domain: 'Lookalike domain',
  suspicious_link: 'Suspicious link',
  urgency_or_threat: 'Urgency or threat',
  credential_request: 'Asks for credentials',
  payment_or_gift_card_request: 'Asks for payment or gift cards',
  sender_mismatch: 'Sender does not match',
  impersonation: 'Impersonation',
  unexpected_attachment: 'Unexpected attachment',
  too_good_to_be_true: 'Too good to be true',
  poor_grammar_or_formatting: 'Poor grammar or formatting',
}

export const CHANNEL_LABELS: Record<ScenarioType, string> = {
  email: 'Email',
  voice: 'Phone call',
  web: 'Website',
}

export const CHANNEL_PLURALS: Record<ScenarioType, string> = {
  email: 'emails',
  voice: 'phone calls',
  web: 'websites',
}

export const ANALYSIS_KIND_LABELS: Record<AnalysisKind, string> = {
  email: 'Email',
  sms: 'Text message',
  url: 'Link',
}
