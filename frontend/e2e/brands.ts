// Scenarios for real companies whose colours stress the branded layouts: a very light
// brand colour, a black one, companies Simple Icons has no icon for (wordmark), and
// companies with a presentation of their own (src/scenario/brand/presentation.ts). The
// shipped demo pool covers the rest. Like every example, the addresses and links use the
// reserved .test TLD and the phone numbers are in the fictional 555-01xx range.
import type { Organization, Scenario } from '../src/api/types.ts'
import { ORGANIZATIONS } from './support.ts'

function organization(id: string): Organization {
  const found = ORGANIZATIONS.get(id)
  if (!found) throw new Error(`${id} is not in organizations.json`)
  return found
}

export type BrandCase = { name: string; why: string; scenario: Scenario }

export const BRAND_CASES: BrandCase[] = [
  {
    name: 'email-robinhood',
    why: 'very light brand colour (lime), logo on the black ground',
    scenario: {
      id: 'case-email-robinhood',
      type: 'email',
      difficulty: 2,
      organization: organization('robinhood'),
      content: {
        fromName: 'Robinhood',
        fromAddress: 'support@robinhood-account-review.test',
        subject: 'Your withdrawal of $1,284.50 is on hold',
        body: 'Hi,\n\nWe placed a hold on your withdrawal while we confirm your identity. Confirm within 24 hours to release the funds to your bank.',
        linkText: 'Confirm identity',
        linkUrl: 'https://robinhood-account-review.test/confirm',
      },
    },
  },
  {
    name: 'email-linkedin',
    why: 'no icon in Simple Icons, wordmark in the brand colour on white',
    scenario: {
      id: 'case-email-linkedin',
      type: 'email',
      difficulty: 2,
      organization: organization('linkedin'),
      content: {
        fromName: 'LinkedIn',
        fromAddress: 'messages@linkedin-inmail-notice.test',
        subject: 'You appeared in 14 searches this week',
        body: 'Hi Dana,\n\nRecruiters from 3 companies looked at your profile. Sign in to see who viewed it and reply to their messages.',
        linkText: 'See all views',
        linkUrl: 'https://linkedin-inmail-notice.test/views',
      },
    },
  },
  {
    name: 'voice-dhl',
    why: 'its own red logo on yellow, in a wide caller picture so the wordmark reads',
    scenario: {
      id: 'case-voice-dhl',
      type: 'voice',
      difficulty: 2,
      organization: organization('dhl'),
      content: {
        callerId: '(415) 555-0148',
        claimedIdentity: 'DHL Express delivery desk',
        transcript:
          'Hello, this is the DHL Express delivery desk. Your parcel is held at customs for a fee of four dollars ninety. Press one and enter your card number to release it today.',
      },
    },
  },
  {
    name: 'voice-microsoft',
    why: 'no icon in Simple Icons, the caller picture is the neutral one a phone shows',
    scenario: {
      id: 'case-voice-microsoft',
      type: 'voice',
      difficulty: 3,
      organization: organization('microsoft'),
      content: {
        callerId: '(206) 555-0117',
        claimedIdentity: 'Microsoft support',
        transcript:
          'Hi, I am calling from Microsoft support. Your computer has been sending us error reports. I need you to install a remote access tool so I can fix it before your licence is blocked.',
      },
    },
  },
  {
    name: 'web-uber',
    why: 'black brand colour, logo on white, black button with white label',
    scenario: {
      id: 'case-web-uber',
      type: 'web',
      difficulty: 2,
      organization: organization('uber'),
      content: {
        url: 'https://uber-rider-refunds.test/login',
        pageTitle: 'Sign in to claim your refund',
        brandName: 'Uber',
        formFields: ['Email or phone number', 'Password'],
        submitLabel: 'Continue',
        notice: 'Your trip on 18 November was overcharged by $23.40.',
      },
    },
  },
  {
    name: 'web-amazon',
    why: 'no icon; its own navy header with the white wordmark and its yellow button',
    scenario: {
      id: 'case-web-amazon',
      type: 'web',
      difficulty: 3,
      organization: organization('amazon'),
      content: {
        url: 'https://amazon-order-support.test/ap/signin',
        pageTitle: 'Sign in',
        brandName: 'Amazon',
        formFields: ['Email or mobile phone number', 'Password'],
        submitLabel: 'Continue',
        notice: 'We could not deliver order 113-4820917. Sign in to update your address.',
      },
    },
  },
  {
    name: 'web-snapchat',
    why: 'very light brand colour (yellow) on a sign in page, black label and edge on the yellow button',
    scenario: {
      id: 'case-web-snapchat',
      type: 'web',
      difficulty: 2,
      organization: organization('snapchat'),
      content: {
        url: 'https://snapchat-account-unlock.test/accounts/login',
        pageTitle: 'Log in to Snapchat',
        brandName: 'Snapchat',
        formFields: ['Username or email', 'Password'],
        submitLabel: 'Log in',
        notice: 'Your account was locked after a sign in from a new device.',
      },
    },
  },
  {
    name: 'email-amazon',
    why: 'its own navy header with the white wordmark and its yellow button, in an email',
    scenario: {
      id: 'case-email-amazon',
      type: 'email',
      difficulty: 3,
      organization: organization('amazon'),
      content: {
        fromName: 'Amazon',
        fromAddress: 'order-update@amazon-delivery-notice.test',
        subject: 'Your package could not be delivered',
        body: 'Hello,\n\nWe attempted to deliver order 113-4820917 today. Confirm your address within 48 hours or the package will be returned.',
        linkText: 'Confirm address',
        linkUrl: 'https://amazon-delivery-notice.test/address',
      },
    },
  },
  {
    name: 'web-microsoft',
    why: 'no icon; the grey wordmark and the blue sign in button of its own page',
    scenario: {
      id: 'case-web-microsoft',
      type: 'web',
      difficulty: 3,
      organization: organization('microsoft'),
      content: {
        url: 'https://microsoft-account-verify.test/login',
        pageTitle: 'Sign in',
        brandName: 'Microsoft',
        formFields: ['Email, phone or Skype'],
        submitLabel: 'Next',
        notice: 'Your password expires today. Sign in to keep it.',
      },
    },
  },
  {
    name: 'web-spotify',
    why: 'a dark sign in page, its green logo on black and its green button with a black label',
    scenario: {
      id: 'case-web-spotify',
      type: 'web',
      difficulty: 2,
      organization: organization('spotify'),
      content: {
        url: 'https://spotify-premium-billing.test/login',
        pageTitle: 'Log in to Spotify',
        brandName: 'Spotify',
        formFields: ['Email or username', 'Password'],
        submitLabel: 'Log In',
        notice: 'Your Premium payment failed. Log in to update your card.',
      },
    },
  },
]
