import { describe, expect, it } from 'vitest'
import retention from '../../../../infra/data-retention.json'
import { CONSENT_TEXT } from '../waitlist/consent.ts'
import { privacy } from './content.ts'
import { ACCESS_LOG, BACKUPS, BACKUP_SENTENCE, SERVICE_LOG } from './retention.ts'

// The periods the privacy page and the consent text state for backups and logs, tied to
// infra/data-retention.json, which Terraform applies: the table's point in time recovery
// keeps backupDays (infra/tests/security.tftest.hcl asserts it) and no environment may
// keep its logs longer than logMaxDays (a validation of log_retention_days).
const paragraphs = privacy.sections.flatMap((section) =>
  section.paragraphs.map((p) => (typeof p === 'string' ? p : p.map((part) => (typeof part === 'string' ? part : part.text)).join(''))),
)

describe('backup and log retention texts', () => {
  it('state the backup period the table keeps, word for word', () => {
    expect(BACKUP_SENTENCE).toBe(`After it is deleted, database backups can still restore it for up to ${String(retention.backupDays)} days.`)
    expect(BACKUPS).toBe(
      `This site’s records, such as training records, the waitlist and daily counts, are kept in one database with continuous backups. Anything deleted from it, or past its expiry, can still be restored from those backups for up to ${String(retention.backupDays)} days after it is deleted.`,
    )
    expect(CONSENT_TEXT).toContain(BACKUP_SENTENCE)
    expect(paragraphs.some((p) => p.includes(BACKUP_SENTENCE))).toBe(true)
    expect(paragraphs).toContain(BACKUPS)
  })

  it('state the longest log period any environment may keep, word for word', () => {
    expect(ACCESS_LOG).toContain(`is kept for up to ${String(retention.logMaxDays)} days, then deleted, usually within a few days.`)
    expect(ACCESS_LOG).toContain('your IP address, your browser’s user agent')
    // This site's API only: the account may hold older resources the page does not describe
    // (infra/README.md, Legacy resources to remove after cutover).
    expect(ACCESS_LOG.startsWith('Every request to this site’s API, ')).toBe(true)
    expect(SERVICE_LOG.startsWith('The API’s own logs ')).toBe(true)
    expect(paragraphs).toContain(ACCESS_LOG)
    expect(paragraphs).toContain(SERVICE_LOG)
  })

  it('make no deletion promise that leaves out the backups or the logs', () => {
    for (const text of [CONSENT_TEXT, ...paragraphs]) {
      if (/\bdeleted\b/.test(text) && !/access log|logs/.test(text) && text !== BACKUPS) {
        expect(text, 'a deletion sentence must say how long backups keep it').toContain(BACKUP_SENTENCE)
      }
      expect(text).not.toMatch(/keeps nothing|is never kept|never stores your IP/)
    }
  })
})
