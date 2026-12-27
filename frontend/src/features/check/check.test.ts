// What the checker tells a person. The reading underneath is held to the backend by
// parity.test.ts; this is about the words: the right sign for each trick, never a promise
// that something is safe, and never an accusation.
import { describe, expect, it } from 'vitest'
import cases from '../../../../backend/tests/fixtures/link_checks.json' with { type: 'json' }
import { check, type Checked, type Result } from './check.ts'
import { SAMPLES, howItWorks } from './content.ts'
import { COMPANIES } from './imitation.ts'

function result(input: string): Result {
  const checked = check(input)
  if (checked.kind !== 'result') throw new Error(`${input} was read as ${checked.kind}`)
  return checked.result
}
const signs = (input: string) => result(input).signs.map((sign) => sign.id)
const words = (checked: Checked): string =>
  checked.kind === 'result'
    ? [checked.result.heading, checked.result.summary, ...checked.result.signs.flatMap((sign) => [sign.title, sign.detail]), ...checked.result.steps, checked.result.onward ? words({ kind: 'result', result: checked.result.onward }) : ''].join(' ')
    : checked.kind === 'unreadable'
      ? `${checked.title} ${checked.detail}`
      : ''

describe('what was pasted', () => {
  it('says nothing about an empty box', () => {
    expect(check('').kind).toBe('empty')
    expect(check('  \n ').kind).toBe('empty')
  })

  it.each(['hello', 'my bank called me', 'report.pdf', '+1 555 0100', 'https://', 'co.uk', '@', 'someone@', 'x'.repeat(5000)])('asks for a link or an address instead of guessing: %s', (input) => {
    expect(check(input).kind).toBe('unreadable')
  })

  it('does not call another kind of link a web address', () => {
    const checked = check('javascript:alert(1)')
    expect(checked).toMatchObject({ kind: 'unreadable', title: 'This does not open a web page' })
    expect(check('ftp://example.com/file').kind).toBe('unreadable')
  })

  it('finds the link in a whole message, and says that it read only that', () => {
    const found = result('Your parcel is on hold. Pay here: https://usps-verify-pay.com/pay. Thanks!')
    expect(found.domain).toBe('usps-verify-pay.com')
    expect(found.partOfMore).toBe(true)
    expect(result('https://www.chase.com/').partOfMore).toBe(false)
  })

  it('reads a sender with and without a name, a mailto link and an address in brackets', () => {
    for (const input of ['PayPal <service@paypal.com>', '"PayPal" <service@paypal.com>', 'service@paypal.com', 'mailto:service@paypal.com?subject=Hi', '<service@paypal.com>']) {
      expect(result(input)).toMatchObject({ kind: 'sender', domain: 'paypal.com' })
    }
  })

  it('reads a link with an @ in it as the link it is', () => {
    expect(result('https://www.paypal.com@evil.test/')).toMatchObject({ kind: 'link', domain: 'evil.test' })
    expect(result('paypal.com@evil.test/login')).toMatchObject({ kind: 'link', domain: 'evil.test' })
  })

  it('does not take a link without a slash after its host for a mailbox', () => {
    expect(result('https://www.paypal.com@evil.test')).toMatchObject({ kind: 'link', domain: 'evil.test', outcome: 'warning' })
    expect(result('www.paypal.com:login@evil.test')).toMatchObject({ kind: 'link', domain: 'evil.test', outcome: 'warning' })
    expect(result('From:service@paypal.com')).toMatchObject({ kind: 'sender', domain: 'paypal.com' })
  })

  it('reads a link that was made harmless for sharing', () => {
    expect(result('hxxps://www[.]paypal[.]com/signin')).toMatchObject({ kind: 'link', domain: 'paypal.com', outcome: 'known' })
    expect(result('hxxp://paypa1[.]com')).toMatchObject({ domain: 'paypa1.com', outcome: 'warning' })
    expect(result('paypa1(.)com')).toMatchObject({ domain: 'paypa1.com' })
  })

  it('joins a link that was broken over two lines, as a browser does', () => {
    expect(result('https://chase.com\n.evil.test/').domain).toBe('evil.test')
  })
})

describe('the part that counts', () => {
  it('is split out of the address so that it can be marked', () => {
    expect(result('https://paypal.com.secure-login.net/a?b#c').shown).toEqual({ before: 'https://paypal.com.', domain: 'secure-login.net', after: '/a?b#c' })
    expect(result('www.chase.com').shown).toEqual({ before: 'www.', domain: 'chase.com', after: '' })
    expect(result('Chase <help@mail.chase.com>').shown).toEqual({ before: 'help@mail.', domain: 'chase.com', after: '' })
    expect(result('http://192.0.2.7/x').shown).toEqual({ before: 'http://', domain: '192.0.2.7', after: '/x' })
  })

  it('leaves out what the browser ignores and shows what it opens', () => {
    expect(result('https://www.paypal.com@evil.test/').shown).toEqual({ before: 'https://', domain: 'evil.test', after: '/' })
    expect(result('http://3221225991/').shown.domain).toBe('192.0.2.7')
  })
})

describe('the outcome', () => {
  it('names a true domain and still says what that does not prove', () => {
    const bank = result('https://www.chase.com/')
    expect(bank).toMatchObject({ outcome: 'known', heading: 'This is Chase’s true domain' })
    expect(bank.summary).toContain('does not make the message')
    const paypal = result('https://www.paypal.com/invoice/p/')
    expect(paypal).toMatchObject({ outcome: 'known', heading: 'This is PayPal’s true domain' })
    expect(paypal.signs.map((sign) => sign.id)).toEqual(['user-content'])
  })

  it('never lets a true sender domain stand as proof', () => {
    const sender = result('alerts@chase.com')
    expect(sender.outcome).toBe('known')
    expect(sender.signs.map((sign) => sign.id)).toEqual(['from-can-be-forged'])
  })

  it('says plainly when nothing gives an address away, and how to be sure', () => {
    const open = result('https://www.wikipedia.org/')
    expect(open).toMatchObject({ outcome: 'nothing', heading: 'Nothing in this address gives it away' })
    expect(open.steps.length).toBeGreaterThan(1)
  })

  it('does not guess about a company’s name under another ending', () => {
    const regional = result('https://www.amazon.co.uk/')
    expect(regional).toMatchObject({ outcome: 'nothing', heading: 'This may or may not be Amazon' })
    expect(regional.signs.map((sign) => [sign.id, sign.tone])).toEqual([['other-ending', 'note']])
  })
})

describe('each trick has its own words', () => {
  it.each([
    ['https://paypal-security-verify.com/login', 'joined-name', 'warning'],
    ['https://paypal.com.secure-login.net/', 'name-in-front', 'warning'],
    ['https://www.bank.com.evil.test/', 'address-in-front', 'warning'],
    ['https://paypa1.com/', 'digits', 'warning'],
    ['https://\u0430pple.com/', 'other-alphabet', 'warning'],
    ['https://b\u00fccher.example/', 'accents', 'careful'],
    ['https://americanexpre\u00df.com/', 'two-readings', 'warning'],
    ['http://192.0.2.7/login', 'number', 'warning'],
    ['http://3221225991/', 'number-disguised', 'warning'],
    ['https://www.paypal.com@evil.test/', 'before-at', 'warning'],
    ['https://evil.test\\@chase.com/', 'backslash', 'warning'],
    ['https://cha\u200bse.com/', 'hidden', 'warning'],
    ['https://p%61ypal.com/', 'coded-letters', 'warning'],
    ['https://a.b.c.d.example.com/', 'long-front', 'careful'],
    ['https://parcel-update.top/', 'ending', 'careful'],
    ['https://project.vercel.app/', 'hosting', 'careful'],
    ['https://bit.ly/3abcd', 'shortener', 'careful'],
    ['https://example.com/paypal/signin', 'name-after-slash', 'careful'],
    ['https://www.paypall.com/', 'one-letter-off', 'careful'],
    ['https://rnicrosoft.com/', 'one-letter-off', 'careful'],
    ['https://uspspackage.com/', 'name-inside', 'careful'],
    ['https://arnazon.com/', 'one-letter-off', 'careful'],
    ['https://www.amazom.com/', 'one-letter-off', 'careful'],
    ['https://dropboxx.com/', 'one-letter-off', 'careful'],
    ['https://amazonsecurity.com/', 'name-inside', 'careful'],
    ['https://appleid-verify.com/', 'name-inside', 'careful'],
    ['https://mychaseonline.com/', 'name-inside', 'careful'],
    ['amazon.support@gmail.com', 'name-not-domain', 'warning'],
    ['https://example.com/apple/signin', 'name-after-slash', 'careful'],
    ['https://irs-refund.com/', 'agency-name', 'careful'],
    ['https://irs.gov.refund.example/', 'agency-name', 'warning'],
    ['refunds@medicare-claims.com', 'agency-name', 'careful'],
    ['IRS Refunds <irs@gmail.com>', 'agency-name', 'warning'],
    ['https://www.irs.gov/refunds', 'government', 'nothing'],
    ['help@ssa.gov', 'from-can-be-forged', 'nothing'],
    ['https://sites.google.com/view/anything', 'published', 'careful'],
    ['https://docs.google.com/forms/d/e/1/viewform', 'published', 'careful'],
    ['https://www.dropbox.com/scl/fi/abc/invoice.pdf', 'published', 'careful'],
    ['http://notice.example/', 'not-protected', 'nothing'],
    ['paypal-support@gmail.com', 'name-not-domain', 'warning'],
    ['PayPal Service <billing@example.com>', 'name-not-domain', 'careful'],
    ['someone@gmail.com', 'free-mailbox', 'nothing'],
    ['security@paypal-security-verify.com', 'joined-name', 'warning'],
    ['"service@paypal.com" <x@evil.test>', 'shows-another-address', 'warning'],
  ])('%s: %s', (input, id, outcome) => {
    expect(signs(input)).toContain(id)
    expect(result(input).outcome).toBe(outcome)
  })

  it('names whose page a borrowed address is dressed up as', () => {
    expect(signs('https://sites.google.com/view/paypal-login')).toEqual(['published', 'name-after-slash'])
    expect(signs('https://sites.google.com/view/anything')).toEqual(['published'])
    expect(result('https://www.dropbox.com/login').outcome).toBe('known')
  })

  it('does not say that the company controls, or can explain, a page that somebody else made on its domain', () => {
    const page = result('https://sites.google.com/view/paypal-login')
    expect(page.othersPublish).toBe(true)
    expect(page.steps.join(' ')).not.toContain('Google')
    expect(result('https://www.chase.com/').othersPublish).toBe(false)
  })

  it('leads to the office itself when an address borrows its name', () => {
    expect(result('https://irs-refund.com/').steps.join(' ')).toContain('Reach the IRS your own way: type irs.gov yourself.')
    expect(result('IRS Refunds <irs@gmail.com>').steps.join(' ')).toContain('irs.gov')
  })

  it('treats a name whose code cannot be read as the analyzer does, where a browser takes it at all', () => {
    const checked = check('https://xn--a.com/')
    if (checked.kind !== 'result') return // an older engine refuses the name
    expect(checked.result).toMatchObject({ outcome: 'warning', domain: 'xn--a.com' })
    expect(checked.result.signs.map((sign) => sign.id)).toEqual(['broken-code'])
  })

  it('names the company, the domain it really uses and the one the link opens', () => {
    const [sign] = result('https://paypal-security-verify.com/').signs
    expect(`${String(sign?.title)} ${String(sign?.detail)}`).toMatch(/PayPal.*paypal-security-verify\.com.*paypal\.com/)
  })

  it.each(['https://purchase.com/', 'https://discovery.com/', 'https://applebees.com/', 'https://www.targets.example/', 'https://boxes.com/', 'https://example.com/apple-pie-recipe', 'https://www.discoverlosangeles.com/', 'https://www.switch.com/', 'https://morton.com/', 'https://groupsonline.com/', 'https://amazonas.example/', 'https://example.com/list?target=login', 'https://irish.example/', 'chase.miller@example.com'])(
    'leaves ordinary words alone: %s',
    (input) => {
      expect(result(input)).toMatchObject({ outcome: 'nothing', signs: [] })
    },
  )

  it('says each thing once', () => {
    for (const { input } of cases.links) {
      const checked = check(input)
      if (checked.kind !== 'result') continue
      const ids = checked.result.signs.map((sign) => sign.id)
      expect(ids, input).toEqual([...new Set(ids)])
    }
  })
})

describe('a link that passes you on', () => {
  it('is judged by where it lands', () => {
    const redirect = result('https://www.google.com/url?q=https%3A%2F%2Fpaypal-security-verify.com%2Flogin')
    expect(redirect.outcome).toBe('warning')
    expect(redirect.heading).not.toContain('true domain')
    expect(redirect.signs.map((sign) => sign.id)).toContain('sends-on')
    expect(redirect.onward).toMatchObject({ domain: 'paypal-security-verify.com', outcome: 'warning' })
  })

  it('does not vouch for a plain destination just because the first address is known', () => {
    const redirect = result('https://www.google.com/url?q=https://example.com/')
    expect(redirect).toMatchObject({ outcome: 'careful', onward: { outcome: 'nothing' } })
  })

  it('reads a work mailbox’s scanner link', () => {
    const wrapped = result('https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fpaypa1.com%2F&data=05')
    expect(wrapped.onward).toMatchObject({ domain: 'paypa1.com', outcome: 'warning' })
    // The company named after the slash is where it leads, not a borrowed name.
    expect(signs('https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fwww.paypal.com%2F&data=05')).toEqual(['sends-on'])
  })

  it('mentions a link carried along only when that one has signs of its own', () => {
    expect(signs('https://example.com/login?next=https://www.chase.com/')).toEqual([])
    expect(signs('https://example.com/login?next=https://paypa1.com/')).toEqual(['carries-link'])
  })

  it('stops following a chain that never ends', () => {
    let link = 'https://example.com/'
    for (let step = 0; step < 12; step += 1) link = `https://www.google.com/url?q=${encodeURIComponent(link)}`
    expect(result(link).outcome).not.toBe('known')
  })
})

describe('the words', () => {
  const all = [...cases.links, ...cases.addresses].map(({ input }) => check(input))
  const extra = ['https://bit.ly/x', 'paypal@gmail.com', 'https://www.paypall.com/', 'javascript:x', 'hello', 'https://example.com/paypal', 'https://uspspackage.com/', 'https://irs-refund.com/', 'https://www.irs.gov/', 'https://sites.google.com/view/x', 'irs@gmail.com', 'https://xn--a.com/'].map(check)

  it('never call anything safe, real or legitimate, and never accuse', () => {
    for (const checked of [...all, ...extra]) {
      expect(words(checked)).not.toMatch(/\bsafe\b|\bsafely\b|legitimate|\bgenuine\b|\btrustworthy\b|is a scam\b|is fraud|criminal/i)
    }
  })

  it('never miss a sign the analyzer calls high', () => {
    for (const expected of cases.links) {
      if (!expected.findings?.some(([, severity]) => severity === 'high')) continue
      // Text with a space in it is read as a message with a link inside, not as one link.
      if (expected.input.includes(' ')) continue
      const checked = check(expected.input)
      if (checked.kind === 'result') expect(checked.result.outcome, expected.input).toBe('warning')
    }
  })

  it('never give a true domain to an address the analyzer does not', () => {
    for (const expected of cases.links) {
      const checked = check(expected.input)
      if (checked.kind === 'result' && checked.result.outcome === 'known') expect(expected.owner, expected.input).toBeTruthy()
    }
  })

  it('keep to the copy rules', () => {
    for (const checked of [...all, ...extra]) {
      if (checked.kind !== 'result') continue
      for (const text of [checked.result.heading, ...checked.result.signs.map((sign) => sign.title), ...checked.result.steps]) {
        if (/[a-z0-9]-[a-z0-9]+[a-z0-9.-]*\.[a-z]/i.test(text)) continue // a host name with a hyphen, as written
        expect(text).not.toMatch(/\S-\S|\s-\s|[–—!]/)
      }
    }
  })
})

describe('the examples to try', () => {
  it('each show something different', () => {
    const outcomes = SAMPLES.map(({ value }) => `${result(value).outcome} ${String(result(value).signs[0]?.id)}`)
    expect(new Set(outcomes).size).toBe(SAMPLES.length)
  })
})

describe('what the page says about itself', () => {
  it('counts the companies it knows', () => {
    const said = /more than (\d+) companies/.exec(howItWorks.items.map((item) => item.body).join(' '))?.[1]
    expect(COMPANIES.length).toBeGreaterThan(Number(said))
  })
})
