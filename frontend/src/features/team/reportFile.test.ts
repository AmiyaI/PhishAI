import { describe, expect, it } from 'vitest'
import type { TeamReport } from '../../api/types.ts'
import { MEMBERS, REPORT } from '../../test/team.ts'
import { csvCell, reportCsv, reportFileName, toCsv } from './reportFile.ts'

/** Reads the file back as a spreadsheet does, so the tests are about cells and not about commas. */
function cells(csv: string): string[][] {
  const rows: string[][] = [[]]
  const pattern = /"((?:[^"]|"")*)"(,|\r\n)/gu
  const text = csv.replace(/^\ufeff/, '')
  let read = 0
  for (const match of text.matchAll(pattern)) {
    expect(match.index).toBe(read)
    read += match[0].length
    rows.at(-1)?.push((match[1] ?? '').replaceAll('""', '"'))
    if (match[2] === '\r\n') rows.push([])
  }
  expect(read).toBe(text.length)
  return rows.slice(0, -1)
}

const named = (name: string): TeamReport => ({ ...REPORT, members: MEMBERS.slice(0, 1).map((member) => ({ ...member, name })) })

describe('a cell of the file', () => {
  it.each([
    ['=HYPERLINK("https://example.test","Ana")'],
    ['+1+1'],
    ['-2+3'],
    ['@SUM(A1:A9)'],
    ['  =1+1'],
    ['\t=1+1'],
    ['\r=1+1'],
    ['＝1+1'],
    ['|cmd'],
    ['%0A=1'],
  ])('never runs as a formula: %s', (typed) => {
    expect(csvCell(typed)).toBe(`"'${typed.replaceAll('"', '""')}"`)
  })

  it('leaves ordinary names, days and numbers as they are', () => {
    expect(csvCell('Ana-Maria O’Neil')).toBe('"Ana-Maria O’Neil"')
    expect(csvCell('2026-12-27')).toBe('"2026-12-27"')
    expect(csvCell(12)).toBe('"12"')
  })

  it('keeps quotes, separators and line breaks inside the cell', () => {
    expect(cells(toCsv([['Ana "Ace", Ltd; x\r\n=1', 'next']]))).toEqual([['Ana "Ace", Ltd; x\r\n=1', 'next']])
  })
})

describe('the report as a file', () => {
  it('has one row for each person and training, with the days as they were counted', () => {
    const rows = cells(reportCsv(REPORT))
    expect(rows).toHaveLength(1 + MEMBERS.length * REPORT.training.length)
    expect(new Set(rows.map((row) => row.length))).toEqual(new Set([14]))
    expect(rows[1]).toEqual(['Harbor Dental', '2026-12-27', 'Dana Whitfield', 'member-dana', 'Owner', '2026-11-02', '9', '2026-12-22', '3', 'Monthly', '2026-12-16', '2027-01-15', 'Done', '2026-12-22'])
  })

  it('keeps a person in a team with no training yet', () => {
    const rows = cells(reportCsv({ ...REPORT, training: [], members: MEMBERS.map((member) => ({ ...member, training: [] })) }))
    expect(rows).toHaveLength(1 + MEMBERS.length)
    expect(rows[5]?.slice(2, 9)).toEqual(['Priya Raman', 'member-priya', 'Member', '2026-12-18', '0', '', ''])
  })

  it('cannot be made to run what a person typed as their name, or the owner as the team’s', () => {
    const attack = '=cmd|\' /C calc\'!A0'
    const rows = cells(reportCsv({ ...named(attack), name: '@team' }))
    for (const row of rows.slice(1)) {
      expect(row[2]).toBe(`'${attack}`)
      expect(row[0]).toBe("'@team")
    }
  })

  it('says what was done and nothing about the rest: no accuracy, click rates or law', () => {
    expect(reportCsv(REPORT)).not.toMatch(/accuracy|percent|click|complian|certif|regulat|law/i)
  })

  it('is named by its day, never by what someone typed', () => {
    expect(reportFileName(named('../../x'))).toBe('phishai-team-report-2026-12-27.csv')
  })
})
