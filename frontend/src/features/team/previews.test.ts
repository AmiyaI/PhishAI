import { describe, expect, it } from 'vitest'
import { REPORT } from '../../test/team.ts'
import { invitationPreview, recordPreview } from '../business/previews.ts'
import { DISCLOSURE } from './disclosure.ts'
import { formatDay, formatLongDay, statusWithDay, trainingTitle } from './format.ts'

const plain = (text: string) => text.replaceAll('\u00a0', ' ')

// The pictures on the public page about teams are typed there, since that page never loads this feature. Here they are
// held to what the feature says, so a change to a page of it cannot leave the public page showing the old one.
describe('the picture of the report on the page about teams', () => {
  const period = REPORT.training[0]
  if (!period) throw new Error('The test team has no training')

  it('names the training, its count and each outcome as the report does', () => {
    expect(recordPreview.training).toBe(plain(`${trainingTitle(period)}, due ${formatDay(period.dueOn)}`))
    expect(recordPreview.count).toBe(`${String(period.done)} of ${String(period.expected)} done`)
    const shown = recordPreview.people.map(({ name, done }) => [name, done ? `Done on ${done}` : 'To do'])
    const real = REPORT.members.map((member) => {
      const record = member.training.find((candidate) => candidate.periodId === period.id)
      return [member.name, record ? plain(statusWithDay(record.status, record.completedOn)) : null]
    })
    expect(shown).toEqual(real)
  })

  it('has the report’s title and dates', () => {
    expect(recordPreview.title).toBe(`Phishing awareness training: ${REPORT.name}`)
    expect(recordPreview.period).toBe(plain(`Practice done on PhishAI from ${formatLongDay(REPORT.since)} to ${formatLongDay(REPORT.today)}.`))
  })
})

describe('the picture of the invitation on the page about teams', () => {
  it('promises nothing the page a person reads before joining does not say', () => {
    const never = DISCLOSURE.neverSees.map((line) => line.replace(/\.$/, ''))
    for (const line of invitationPreview.never) expect(never).toContain(line)
  })

  it('has a line for everything the managers see', () => {
    // One for each thing: shorter than the join page, and leaving none out.
    const said = invitationPreview.sees.join(' ')
    for (const word of ['name', 'joined', 'rounds', 'last day', 'training', 'accuracy']) expect(said).toContain(word)
  })
})
