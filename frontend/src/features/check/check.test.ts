// What the checker tells a person. The reading underneath is held to the backend by
// parity.test.ts; this is about the words: the right sign for each trick, never a promise
// that something is safe, and never an accusation.
import { describe, expect, it } from 'vitest'
import cases from '../../../../backend/tests/fixtures/link_checks.json' with { type: 'json' }
import { AHEAD } from '../../test/checkerAhead.ts'
import { check, MAX_LENGTH, type Checked, type Result } from './check.ts'
import { SAMPLES, howItWorks } from './content.ts'
import { COMPANIES } from './imitation.ts'
import { mayBeHonest } from './names.ts'
import { chosenWords } from './signs.ts'

function result(input: string): Result {
  const checked = check(input)
  if (checked.kind !== 'result') throw new Error(`${input} was read as ${checked.kind}`)
  return checked.result
}
const signs = (input: string) => result(input).signs.map((sign) => sign.id)
const words = (checked: Checked): string =>
  checked.kind === 'result'
    ? [checked.result.heading, checked.result.summary, checked.result.advice, ...checked.result.signs.flatMap((sign) => [sign.title, sign.detail]), ...checked.result.steps, checked.result.onward ? words({ kind: 'result', result: checked.result.onward }) : ''].join(' ')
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

  it('reads a long message, and says so when a text is too long instead of calling it no address', () => {
    expect(result(`${'Dear customer, your account is limited. '.repeat(150)} https://paypa1.com`)).toMatchObject({ domain: 'paypa1.com', outcome: 'warning' })
    expect(check('word '.repeat(MAX_LENGTH))).toMatchObject({ kind: 'unreadable', title: 'This is too long to read here' })
  })

  it('reads a very long link, says that its length is odd, and does not fill the screen with it', () => {
    const long = result(`https://example.com/?data=${'a'.repeat(9000)}`)
    expect(long.outcome).toBe('careful')
    expect(long.signs.map((sign) => sign.id)).toEqual(['very-long'])
    expect(long.shown.after.length).toBeLessThan(1000)
  })

  it('stays quick on a text made to be slow', () => {
    for (const unit of ['a', '@', 'a@', '[', '<a ', 'https://', 'a.com ', 'a@b.com ', '<a href=', '-', 'x <https://a.com> ', ' ', 'href=x', '<a href=x', '[a](x', '(', '"', '(a', 'a@b <', 'com-']) {
      for (const start of ['see ', '<a ', '[a](', '']) {
        const started = performance.now()
        check(`${start}${unit.repeat(MAX_LENGTH)}`.slice(0, MAX_LENGTH))
        expect(performance.now() - started, `${start}${unit}`).toBeLessThan(1000)
      }
    }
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

  it.each([
    '"https://paypal-login.com"', '\u201chttps://paypal-login.com\u201d', "'https://paypal-login.com'", '\u2018https://paypal-login.com\u2019', '\u00abhttps://paypal-login.com\u00bb', '`https://paypal-login.com`',
    '(https://paypal-login.com)', '[https://paypal-login.com]', '{https://paypal-login.com}', '<https://paypal-login.com>', '("https://paypal-login.com")', '"https://paypal-login.com', 'https://paypal-login.com"', 'https://paypal-login.com,', '"paypal-login.com"', '\u201cpaypal-login.com\u201d.',
    'hxxps[:]//paypal-login[.]com', 'hxxps[://]paypal-login[.]com', 'hxxps://paypal-login{.}com',
  ])('reads a link with the marks people put around it: %s', (input) => {
    expect(result(input)).toMatchObject({ kind: 'link', domain: 'paypal-login.com', outcome: 'warning', partOfMore: false })
  })

  it('reads a sender with the marks people put around it, and keeps brackets that belong to a link', () => {
    for (const input of ['"service@paypal.com"', '(service@paypal.com)', '\u201cPayPal <service@paypal.com>\u201d', 'service[@]paypal[.]com', 'service[at]paypal[.]com']) expect(result(input), input).toMatchObject({ kind: 'sender', domain: 'paypal.com' })
    expect(result('https://en.wikipedia.org/wiki/Mercury_(planet)').shown.after).toBe('/wiki/Mercury_(planet)')
    expect(result('(https://en.wikipedia.org/wiki/Mercury_(planet))').shown.after).toBe('/wiki/Mercury_(planet)')
    expect(result('http://[2001:db8::1]/').domain).toBe('2001:db8::1')
  })

  it('joins a link that was broken over two lines, as a browser does', () => {
    expect(result('https://chase.com\n.evil.test/').domain).toBe('evil.test')
  })
})

describe('more than one address', () => {
  const PASTES: [string, string][] = [
    ['Your account is limited. Help: https://www.paypal.com/help Restore it now at https://paypa1-secure.com/login', 'paypa1-secure.com'],
    ['https://www.paypal.com <https://paypa1.com/login>', 'paypa1.com'],
    ['[https://www.paypal.com](https://paypa1.com/login)', 'paypa1.com'],
    ['<a href="https://paypa1.com/login">https://www.paypal.com</a>', 'paypa1.com'],
    ['https://www.paypal.com\nhttps://paypa1.com', 'paypa1.com'],
    ['https://www.paypal.com\npaypa1.com', 'paypa1.com'],
    ['https://www.paypal.com\thttps://paypa1.com', 'paypa1.com'],
    ['https://www.paypal.com,https://paypa1.com', 'paypa1.com'],
    ['See https://www.paypal.com/help or paypa1.com', 'paypa1.com'],
    ['See https://www.paypal.com/help or paypa1.Com', 'paypa1.com'],
    ['Questions? help@paypal.com or help@paypa1.com', 'paypa1.com'],
    ['From: PayPal <help@paypa1.com>\nTo: me@example.com\n\nSee https://www.paypal.com/help', 'paypa1.com'],
    ['Go to https://www.paypal.com then https://paypal-help.com@192.0.2.7/x', '192.0.2.7'],
  ]
  it.each(PASTES)('leads with the worst, not the first: %s', (input, domain) => {
    expect(result(input)).toMatchObject({ outcome: 'warning', domain })
    expect(result(input).heading).not.toContain('true domain')
  })

  it('lists the others with what each one is', () => {
    const { others, partOfMore } = result(PASTES[0]?.[0] ?? '')
    expect(partOfMore).toBe(true)
    expect(others).toMatchObject([{ domain: 'paypal.com', outcome: 'known', heading: 'This is PayPal’s true domain' }])
  })

  it('never lets a true domain speak for another address', () => {
    for (const [input] of PASTES) expect(result(input).outcome).not.toBe('known')
    for (const other of ['https://unknown-shop.example/', 'someone@unknown-shop.example', 'https://www.chase.com/', 'ftp://unknown-shop.example/x', 'https://broken..example/']) {
      for (const input of [`https://www.paypal.com/ and ${other}`, `${other} and https://www.paypal.com/`]) expect(result(input).outcome, input).not.toBe('known')
    }
    expect(result('https://www.paypal.com/ and https://www.chase.com/').heading).toBe('No address here gives itself away')
    expect(result('https://www.paypal.com/ and ftp://unknown-shop.example/x').unread).toBe(1)
  })

  it('still names a true domain when every address is on it', () => {
    for (const input of ['Sign in at https://www.paypal.com/signin or write to help@paypal.com.', 'https://www.paypal.com\nhelp@paypal.com']) {
      expect(result(input)).toMatchObject({ outcome: 'known', domain: 'paypal.com' })
    }
  })

  it('does not take the words of a message for addresses', () => {
    const found = result('Pay at https://www.paypal.com/x today.To see it, open invoice.zip')
    expect(found).toMatchObject({ outcome: 'known', others: [], unread: 0 })
  })

  it('says when the words of a link show another address than it opens', () => {
    const ids = (input: string) => result(input).signs.map((sign) => `${sign.id} ${sign.tone}`)
    expect(ids('https://www.paypal.com <https://unknown-shop.example/a>')).toContain('shows-another-link danger')
    expect(ids('[unknown-shop.example](https://click.mailer.example/a)')).toContain('shows-another-link caution')
    expect(ids('https://www.paypal.com <https://www.paypal.com/signin>').join()).not.toContain('shows-another-link')
    expect(ids('https://youtube.com/watch <https://youtu.be/x>').join()).not.toContain('shows-another-link')
    // A scanner at work that passes on to the address shown.
    expect(ids('https://www.paypal.com/ <https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fwww.paypal.com%2F>').join()).not.toContain('shows-another-link')
    expect(ids('[Click here](https://unknown-shop.example/a)')).toEqual([])
  })
})

describe('an address that is a whole ending', () => {
  it.each(['https://gov.uk/vehicle-tax', 'https://nhs.uk/x', 'gov.uk'])('is read when a site is there: %s', (input) => {
    expect(result(input)).toMatchObject({ outcome: 'nothing', signs: [] })
  })
  it.each(['https://s3.amazonaws.com/b/login.html', 'https://s3.us-east-1.amazonaws.com/b/login.html'])('is a page anyone can put there when it stores files: %s', (input) => {
    expect(result(input)).toMatchObject({ outcome: 'careful', othersPublish: true, shown: { domain: new URL(input).hostname } })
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
    expect(bank.advice).toContain('does not make the message')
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
    ['https://xn--80ak6aa92e.com/', 'other-alphabet', 'warning'],
    ['https://\u0441\u04bb\u0430\u0455\u0435.com/', 'other-alphabet', 'warning'],
    ['https://\u304a\u540d\u524d.com/', 'accents', 'careful'],
    ['https://bank-of-america-alert.com/login', 'joined-name', 'warning'],
    ['https://wells-fargo-verify.com', 'joined-name', 'warning'],
    ['https://american-express-secure.com', 'joined-name', 'warning'],
    ['https://cash-app-support.com', 'joined-name', 'warning'],
    ['https://bank-of-america.com/', 'written-apart', 'careful'],
    ['https://pay-pal.com/', 'written-apart', 'careful'],
    ['https://face-book-login.com/', 'written-apart', 'careful'],
    ['bank-of-america-alerts@gmail.com', 'name-not-domain', 'warning'],
    ['paypa1.support@gmail.com', 'name-not-domain', 'warning'],
    ['https://amazonprimerenewal.com/', 'name-inside', 'careful'],
    ['https://amazonrefunds.com', 'name-inside', 'careful'],
    ['https://steamcommunlty.com/', 'one-letter-off', 'careful'],
    ['https://steamcommunity-trade.com', 'name-inside', 'careful'],
    ['https://micros0ftonline.com/', 'digits', 'warning'],
    ['https://chasebanking.com', 'name-inside', 'careful'],
    ['https://upsredelivery.com', 'name-inside', 'careful'],
    ['https://securepaypal.evil-site.com/', 'name-inside', 'careful'],
    ['https://paypallogin.evil-site.com/', 'name-inside', 'careful'],
    ['https://paypa1.secure-login.com/', 'digits', 'warning'],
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
    ['https://lnkd.in/eX4mPl3', 'shortener', 'careful'],
    ['https://www.linkedin.com/slink?code=abc', 'shortener', 'careful'],
    ['https://aka.ms/abc', 'shortener', 'careful'],
    ['https://amzn.to/abc', 'shortener', 'careful'],
    ['https://fb.me/abc', 'shortener', 'careful'],
    ['https://www.google.com/url?sa=t', 'shortener', 'careful'],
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
    ['https://dropbox.com/scl/fi/abc/invoice.pdf?dl=0', 'published', 'careful'],
    ['https://dl.dropboxusercontent.com/s/abc/login.html', 'published', 'careful'],
    ['https://forms.office.com/r/abc', 'published', 'careful'],
    ['https://forms.microsoft.com/r/abc', 'published', 'careful'],
    ['https://customervoice.microsoft.com/x', 'published', 'careful'],
    ['https://sway.office.com/x', 'published', 'careful'],
    ['https://app.box.com/s/abc', 'published', 'careful'],
    ['https://acme.box.com/s/abc', 'published', 'careful'],
    ['https://evil.sharepoint.com/x', 'published', 'careful'],
    ['https://mybank.weebly.com/', 'published', 'careful'],
    ['https://a.glitch.me', 'published', 'careful'],
    ['https://a.godaddysites.com', 'published', 'careful'],
    ['https://x.wordpress.com', 'published', 'careful'],
    ['https://ipfs.io/ipfs/x', 'published', 'careful'],
    ['https://forms.gle/abc', 'published', 'careful'],
    ['https://1drv.ms/x', 'published', 'careful'],
    ['http://notice.example/', 'not-protected', 'nothing'],
    ['paypal-support@gmail.com', 'name-not-domain', 'warning'],
    ['PayPal Service <billing@example.com>', 'name-not-domain', 'careful'],
    ['someone@gmail.com', 'free-mailbox', 'nothing'],
    ['security@paypal-security-verify.com', 'joined-name', 'warning'],
    ['"service@paypal.com" <x@evil.test>', 'shows-another-address', 'warning'],
    ['https://e-zpass.com-tollpay.vip', 'ending-inside', 'warning'],
    ['https://sunpass.com-pay.xin/us', 'ending-inside', 'warning'],
    ['https://dmv-ny.gov-pay.cc', 'ending-inside', 'warning'],
    ['https://ssa-gov.com', 'says-gov', 'careful'],
    ['help@ssa-gov.com', 'says-gov', 'careful'],
    ['https://parcel-update.vip/', 'ending', 'careful'],
  ])('%s: %s', (input, id, outcome) => {
    expect(signs(input)).toContain(id)
    expect(result(input).outcome).toBe(outcome)
  })

  it.each([
    'https://apple.stackexchange.com/questions/1', 'https://steam.fandom.com/wiki', 'https://apple.slashdot.org/', 'https://zoom.harvard.edu/', 'https://github.mit.edu/',
    'https://www.box-office.com/', 'https://discover-ireland.com', 'https://chevy-chase.com', 'https://a77.com/',
  ])('asks for a second look, no more, where the name is as likely the thing: %s', (input) => {
    expect(result(input)).toMatchObject({ outcome: 'careful' })
    expect(result(input).steps.join(' ')).not.toContain('delete')
  })

  it.each(['https://chase-login.com', 'https://apple.com.unknown-shop.example', 'https://chase-club.xyz', 'https://zoom.account-help.com', 'https://b0x-login.com', 'https://apple-id.example'])(
    'keeps the strong warning when something else is there too: %s',
    (input) => {
      expect(result(input).outcome).toBe('warning')
    },
  )

  it.each(['https://www.youtube-nocookie.com/embed/x', 'https://www.google-analytics.com/', 'https://acme.okta-emea.com/'])('knows a company’s other domains: %s', (input) => {
    expect(result(input).outcome).toBe('known')
  })

  it.each(['Chase Smith <chase.smith@gmail.com>', 'Ed Norton <ed.norton@gmail.com>', 'Norton, Mary <mary@yahoo.com>', 'Apple Martin <apple@gmail.com>', 'Steam Cleaning Service <hello@gmail.com>', 'Discover Ireland <hello@gmail.com>'])(
    'does not take a person or a thing for a company: %s',
    (input) => {
      expect(result(input).outcome).toBe('nothing')
      expect(signs(input)).toEqual(['free-mailbox'])
    },
  )

  it.each(['Chase <a@gmail.com>', 'Chase Bank <a@gmail.com>', 'Apple Support <a@gmail.com>', 'Norton 360 <a@gmail.com>', 'DHL Paket <a@gmail.com>', 'AT&T <a@gmail.com>', 'My Bank of America <a@gmail.com>'])(
    'knows a company in a sender’s name: %s',
    (input) => {
      expect(signs(input)).toContain('name-not-domain')
      expect(result(input).outcome).toBe('warning')
    },
  )

  it('does not hold it against an article that it names a company', () => {
    for (const input of ['https://news.example/2024/google-antitrust', 'https://en.wikipedia.org/wiki/PayPal']) {
      expect(result(input).outcome, input).toBe('nothing')
      expect(signs(input), input).toEqual(['name-after-slash'])
    }
  })

  it('does not send anyone to the company behind a short link', () => {
    const link = result('https://lnkd.in/eX4mPl3')
    expect(link.passesOn).toBe(true)
    expect(link.steps.join(' ')).not.toContain('LinkedIn')
    expect(result('https://www.linkedin.com/in/someone')).toMatchObject({ outcome: 'known', passesOn: false })
  })

  it('names whose page a borrowed address is dressed up as', () => {
    expect(signs('https://sites.google.com/view/paypal-login')).toEqual(['published', 'name-after-slash'])
    expect(signs('https://sites.google.com/view/anything')).toEqual(['published'])
    for (const own of ['https://www.dropbox.com/login', 'https://www.box.com/', 'https://www.instagram.com/']) expect(result(own).outcome, own).toBe('known')
    expect(result('https://www.weebly.com/').outcome).toBe('nothing')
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

  it.each(['https://purchase.com/', 'https://discovery.com/', 'https://applebees.com/', 'https://www.targets.example/', 'https://boxes.com/', 'https://example.com/apple-pie-recipe', 'https://www.discoverlosangeles.com/', 'https://www.switch.com/', 'https://morton.com/', 'https://groupsonline.com/', 'https://amazonas.example/', 'https://example.com/list?target=login', 'https://irish.example/', 'chase.miller@example.com', 'https://sevenmobile.com/', 'https://papal-visit.example/', 'https://s-team.example/', 'https://look-at-t-shirts.example/', 'https://up5.example.com/', 'https://boxing.example.com/'])(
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

describe('a company’s name on an address anyone can take', () => {
  it.each([
    'https://paypal.vercel.app/login', 'https://paypal.vercel.app', 'https://paypal.netlify.app', 'https://wellsfargo.blogspot.com', 'https://paypal.firebaseapp.com', 'https://netflix.webflow.io', 'https://usps.duckdns.org',
    'https://coinbase.wixsite.com', 'https://amazon.uk.com', 'https://chase.pages.dev/signin', 'https://apple.trycloudflare.com/verify', 'https://secure.chase.ngrok-free.app',
  ])('is a strong sign, and never “another country’s site”: %s', (input) => {
    const found = result(input)
    expect(found.outcome).toBe('warning')
    expect(found.signs.map((sign) => sign.id)).toContain('name-on-hosting')
    expect(words({ kind: 'result', result: found })).not.toContain('another country')
  })

  // An everyday word, or a service where companies keep their own code pages: anyone can take it, and they may be the one who did.
  it.each(['https://chase.pages.dev', 'https://apple.trycloudflare.com', 'https://paypal.github.io', 'https://netflix.github.io/'])('asks for a second look where it may be honest: %s', (input) => {
    expect(result(input).outcome).toBe('careful')
    expect(signs(input)).toEqual(['name-on-hosting'])
  })

  it('never gets a milder answer than an address there that names nobody', () => {
    const weight = { warning: 0, careful: 1, nothing: 2, known: 3 }
    for (const host of ['vercel.app', 'netlify.app', 'github.io', 'pages.dev', 'blogspot.com', 'duckdns.org']) {
      for (const name of ['paypal', 'chase', 'apple', 'usps']) {
        expect(weight[result(`https://${name}.${host}`).outcome], `${name}.${host}`).toBeLessThanOrEqual(weight[result(`https://somebody.${host}`).outcome])
      }
    }
  })
})

describe('a free mailbox', () => {
  it('does not say that whoever runs the mailbox service wrote the message', () => {
    for (const input of ['PayPal Support <paypal.support@gmail.com>', 'someone@gmail.com']) expect(result(input).freeMailbox, input).toBe(true)
    for (const input of ['service@paypal.com', 'someone@example.com', 'https://gmail.com/']) expect(result(input).freeMailbox, input).toBe(false)
  })
})

describe('a name that ends in the middle', () => {
  it.each(['https://www.net-a-porter.com/', 'news@mail.net-a-porter.com', 'https://shop.net-a-porter.com/', 'https://my.gov.au/x', 'https://www.service.gov.uk/', 'https://my-gov.service.gov.uk/'])('leaves honest names alone: %s', (input) => {
    expect(result(input)).toMatchObject({ outcome: 'nothing', signs: [] })
  })
})

describe('a link that passes you on', () => {
  it('judges a page seen through a translator by the page', () => {
    for (const input of ['https://translate.google.com/translate?u=https://paypa1.com', 'https://translate.google.com/translate?hl=en&sl=auto&u=paypa1.com/x']) {
      expect(result(input), input).toMatchObject({ outcome: 'warning', onward: { domain: 'paypa1.com' } })
    }
    const plain = result('https://translate.google.com/translate?u=https://unknown-shop.example')
    expect(plain).toMatchObject({ outcome: 'careful', onward: { domain: 'unknown-shop.example' } })
    expect(plain.heading).not.toContain('true domain')
    expect(result('https://translate.google.com/?sl=en&tl=es&text=hello').outcome).toBe('known')
  })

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
  /** What the site reads in each case: the backend's answer, but for the few where it reads more (ahead.ts). */
  const read = cases.links.map((expected) => ({ ...expected, ...AHEAD[expected.input] }))
  const all = [...cases.links, ...cases.addresses].map(({ input }) => check(input))
  const extra = ['https://bit.ly/x', 'paypal@gmail.com', 'https://www.paypall.com/', 'javascript:x', 'hello', 'https://example.com/paypal', 'https://uspspackage.com/', 'https://irs-refund.com/', 'https://www.irs.gov/', 'https://sites.google.com/view/x', 'irs@gmail.com', 'https://xn--a.com/', 'https://lnkd.in/x', 'https://a-shop.example and https://www.chase.com', 'https://www.chase.com <https://a-shop.example/x>', 'https://apple.stackexchange.com/', 'https://discover-ireland.com', 'https://pay-pal.com', 'https://a77.com', 'https://s3.amazonaws.com/b/x', 'x '.repeat(MAX_LENGTH)].map(check)

  it('never call anything safe, real or legitimate, and never accuse', () => {
    for (const checked of [...all, ...extra]) {
      expect(words(checked)).not.toMatch(/\bsafe\b|\bsafely\b|legitimate|\bgenuine\b|\btrustworthy\b|is a scam\b|is fraud|criminal/i)
    }
  })

  it('show the letters of a name that a browser writes in code', () => {
    for (const input of ['https://お名前.com/', 'https://xn--t8jx73hngb.com/']) {
      expect(result(input).signs[0]).toMatchObject({ id: 'accents', detail: expect.stringContaining('お名前.com') as string })
    }
  })

  it('never miss a sign the analyzer calls high', () => {
    for (const expected of read) {
      if (!expected.findings?.some(([, severity]) => severity === 'high')) continue
      // Text with a space in it is read as a message with a link inside, not as one link.
      if (expected.input.includes(' ')) continue
      const checked = check(expected.input)
      if (checked.kind !== 'result') continue
      // For an everyday word with nothing else around it the page asks for a second look (README.md).
      const company = COMPANIES.find(({ id }) => id === expected.imitates)
      const mild = company !== undefined && mayBeHonest(company, chosenWords({ host: expected.host ?? '' }))
      if (mild) expect(checked.result.outcome, expected.input).toMatch(/warning|careful/)
      else expect(checked.result.outcome, expected.input).toBe('warning')
    }
  })

  it('never give a true domain to an address the analyzer does not', () => {
    for (const expected of read) {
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
