import type { TeamReport } from '../../api/types.ts'
import { REPEAT_LABELS, ROLE_LABELS, STATUS_LABELS } from './format.ts'

/**
 * A cell a spreadsheet would run as a formula begins with one of these, after any spaces. The
 * names in a report are typed by the people in it, so any cell can be one: `=HYPERLINK(...)` as a
 * display name would send the reader's sheet elsewhere. Such a cell gets an apostrophe in front,
 * which makes it text in Excel, Google Sheets and LibreOffice. The full width forms are there
 * because some versions convert them.
 */
const RUNS_AS_FORMULA = /^[\s\p{Cc}]*[=+\-@\uff1d\uff0b\uff0d\uff20|%]/u

export function csvCell(value: string | number): string {
  const text = String(value)
  const safe = typeof value === 'string' && RUNS_AS_FORMULA.test(text) ? `'${text}` : text
  // Every cell is quoted, so a comma, a semicolon (the separator in some regions) or a line break in a name stays in its cell.
  return `"${safe.replaceAll('"', '""')}"`
}

/** RFC 4180 rows, with the mark that makes Excel read the file as UTF-8. */
export function toCsv(rows: readonly (readonly (string | number)[])[]): string {
  return `\ufeff${rows.map((row) => row.map(csvCell).join(',')).join('\r\n')}\r\n`
}

const COLUMNS = [
  'Team',
  'Report date',
  'Person',
  'Person reference',
  'Role',
  'Joined on',
  'Rounds finished',
  'Last active on',
  'Training rounds',
  'Training repeats',
  'Training starts on',
  'Training due on',
  'Training status',
  'Training completed on',
] as const

/** The report as a file: one row for each person and training, or one for a person with none. Days are YYYY-MM-DD, which every spreadsheet reads. */
export function reportCsv(report: TeamReport): string {
  const periods = new Map(report.training.map((period) => [period.id, period]))
  const rows = report.members.flatMap((member) => {
    const person = [report.name, report.today, member.name, member.id, ROLE_LABELS[member.role], member.joinedOn, member.rounds, member.lastActiveOn ?? '']
    const training = member.training.flatMap((record) => {
      const period = periods.get(record.periodId)
      if (!period) return []
      return [[...person, period.rounds, REPEAT_LABELS[period.repeat], period.startsOn, period.dueOn, STATUS_LABELS[record.status], record.completedOn ?? '']]
    })
    return training.length > 0 ? training : [[...person, '', '', '', '', '', '']]
  })
  return toCsv([COLUMNS, ...rows])
}

export function reportFileName(report: TeamReport): string {
  return `phishai-team-report-${report.today}.csv`
}

/** Hands the visitor a file made in the page: nothing is uploaded or kept anywhere. */
export function downloadCsv(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  document.body.append(link)
  link.click()
  link.remove()
  // The download has begun by the next task; the page keeps no copy.
  setTimeout(() => {
    URL.revokeObjectURL(url)
  }, 0)
}
