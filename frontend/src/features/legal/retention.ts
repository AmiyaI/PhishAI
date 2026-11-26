// How long copies of stored data outlive their deletion, word for word as the stack keeps
// them: infra/data-retention.json holds the numbers, Terraform applies them (the table's
// point in time recovery, and the longest log retention any environment may set) and
// retention.test.ts ties these sentences to that file.

/**
 * Point in time recovery (infra/dynamodb.tf) can restore the table as it was at any moment
 * of the last backupDays, so an item deleted (by the owner or by TTL) stays restorable for
 * that long after its deletion.
 */
export const BACKUP_SENTENCE = 'After it is deleted, database backups can still restore it for up to 35 days.'

export const BACKUPS =
  'This site’s records, such as training records, the waitlist and daily counts, are kept in one database with continuous backups. Anything deleted from it, or past its expiry, can still be restored from those backups for up to 35 days after it is deleted.'

/**
 * The API's access log (infra/api.tf, access_log_settings) records every request's time,
 * source IP address, user agent, route and status, never a body. The sentence names this
 * site's API only: the account may hold other, older resources (infra/README.md, Legacy
 * resources to remove after cutover) that this page does not describe and the stack does
 * not manage. Its retention is
 * log_retention_days, at most logMaxDays; CloudWatch deletes expired records some time
 * after, usually within a few days.
 */
export const ACCESS_LOG =
  'Every request to this site’s API, the server its pages talk to, is recorded in an access log: when it was made, your IP address, your browser’s user agent, which part of the service was called and how it answered, never what you sent. The log is used to investigate abuse and faults, and is kept for up to 30 days, then deleted, usually within a few days.'

/**
 * The function's own log group has the same retention (infra/lambda.tf). What it records
 * is checked against this sentence by backend/tests/api/test_logs_match_the_privacy_page.py:
 * no record holds anything a request sent, and the one field that follows a request's
 * choice (the waitlist outcome: a filled hidden field is not kept) is named here.
 */
export const SERVICE_LOG =
  'The API’s own logs record what it did, such as counts, error types and whether it kept a waitlist request, never what you sent and never your email address, and are kept for the same period.'

/** The site's pages are served by AWS Amplify Hosting, which keeps access logs of its own. */
export const HOSTING_LOG = 'The site’s pages are served by AWS Amplify, which keeps its own logs of page requests.'
