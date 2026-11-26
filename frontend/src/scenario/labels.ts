import type { AnalysisKind, IndicatorCategory, KnownIndicatorCategory, ScenarioType } from '../api/types.ts'

/** Keyed by every category this build knows, so a category added to the contract needs a label here. */
export const INDICATOR_LABELS: Record<KnownIndicatorCategory, string> = {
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
  code_request: 'Asks for a one-time code',
  money_transfer_request: 'Asks you to move money',
  remote_access_request: 'Asks for remote access or an install',
  personal_information_request: 'Asks for personal information',
  callback_request: 'Asks you to call a number it gives',
  secrecy_request: 'Asks you to keep it secret',
}

/** What a category this build does not know is called: a newer API may send one. */
export const OTHER_INDICATOR_LABEL = 'Other warning sign'

export function isKnownIndicator(category: IndicatorCategory): category is KnownIndicatorCategory {
  return Object.hasOwn(INDICATOR_LABELS, category)
}

/** The label of a red flag category, or a neutral generic one for a category this build does not know. */
export function indicatorLabel(category: IndicatorCategory): string {
  return isKnownIndicator(category) ? INDICATOR_LABELS[category] : OTHER_INDICATOR_LABEL
}

export type IndicatorCount = { category: IndicatorCategory; missed: number; seen: number }
export type IndicatorRow = { key: string; label: string; missed: number; seen: number }

/**
 * Per category counts as rows to show, in the order given. Categories this build does not
 * know are counted together in one generic row, where the first of them stood, so they
 * neither repeat a label nor disappear.
 */
export function indicatorRows(counts: readonly IndicatorCount[]): IndicatorRow[] {
  const rows: IndicatorRow[] = []
  let other: IndicatorRow | undefined
  for (const { category, missed, seen } of counts) {
    if (isKnownIndicator(category)) {
      rows.push({ key: category, label: INDICATOR_LABELS[category], missed, seen })
    } else if (other) {
      other.missed += missed
      other.seen += seen
    } else {
      other = { key: 'other', label: OTHER_INDICATOR_LABEL, missed, seen }
      rows.push(other)
    }
  }
  return rows
}

/**
 * Rows ordered by what the learner missed, most first, as the API sends them: the generic row
 * stands for several categories, so its place is where its summed misses belong, not where its
 * first member stood.
 */
export function otherInPlace(rows: readonly IndicatorRow[]): IndicatorRow[] {
  const other = rows.find((row) => row.key === 'other')
  if (!other) return [...rows]
  const rest = rows.filter((row) => row !== other)
  const at = rest.findIndex((row) => row.missed < other.missed)
  return at === -1 ? [...rest, other] : [...rest.slice(0, at), other, ...rest.slice(at)]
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

/** Shown in place of a call recording that failed to load; the transcript stays on screen. */
export const AUDIO_FAILED_MESSAGE = 'The recording did not load. Every word of the call is in the transcript below.'

/**
 * A lesson that holds for every scenario in a channel, phishing or legitimate, shown with
 * each result. The call screen shows the company's picture, as caller ID apps do for a
 * spoofed number too, so the result says what that picture is worth.
 */
export const CHANNEL_NOTES: Partial<Record<ScenarioType, string>> = {
  voice:
    'Caller ID proves nothing. The name, number and picture on a call screen are whatever the caller sets, so a scam call can look exactly like the company. When in doubt, hang up and call the number on the company’s website or your card.',
}
