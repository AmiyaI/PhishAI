// Landing page copy, kept in one place so a test can check it against the
// copy rules in docs/design-rules.md (no hyphens, no exclamation marks, no
// filler words, sentence case). Every claim here is a fact about the product.


export const hero = {
  headingLines: ['Spot phishing without', 'learning it the hard way'],
  subheading:
    'Practice on realistic emails, phone calls and login pages. Make the call, then see the exact red flags that gave each one away.',
  cta: 'Try the demo',
  reassurance: 'Free to try. No account needed.',
}

/**
 * A plain definition of the product and a few facts, near the top of the page: the answer to
 * "what is PhishAI?" in sentences a person, a search engine or an assistant can quote.
 * Every claim is something the code does; none promises a result for learners.
 */
/** For somebody with a strange message in hand now: the way to the checker, which works for everyone. */
export const checkNow = {
  question: 'Got a strange message right now?',
  action: 'Check the link',
  clicked: 'I already clicked',
  /** On the card about checking messages, while the analyzer behind an account cannot be used. */
  card: 'Check a link now',
} as const

export const about = {
  heading: 'What is PhishAI?',
  paragraph:
    'PhishAI is a free phishing awareness trainer for anyone who wants to get better at spotting scams. You read a realistic email, phone call or sign in page, decide whether it is phishing or genuine, and get instant feedback that marks the red flags.',
  facts: [
    { label: 'What it trains', text: 'Recognizing phishing, by finding the red flags in a message.' },
    { label: 'Channels', text: 'Email, phone calls and sign in pages.' },
    { label: 'Try it', text: 'The demo is free and needs no account.' },
    { label: 'What it does not do', text: 'It never sends email, places calls or opens links. Every scenario is written for training.' },
  ],
} as const

export const demo = {
  heading: 'Phishing or legitimate?',
  subheading: 'Make the call on five scenarios for each channel, written for training. Answers you give here are not saved.',
}

/**
 * Key features: four figures and six cards, each a thing the site does today.
 * The figures are typed here and checked against their sources by
 * scripts/key-features.test.ts, which fails when one drifts (the template
 * count in the backend library, the company list, the contract's channels and
 * red flag types). Nothing here claims a result for learners.
 */
export const keyFeatures = {
  heading: 'Key features',
  intro: 'Practice on scams built like the real ones, learn the signs that gave each one away, and keep working on the ones you miss.',
  /** Typed copy, each figure derived from its source of truth by scripts/key-features.test.ts, which fails when they drift. */
  stats: [
    { id: 'templates', value: '250+', label: 'Scenarios', detail: 'Phishing and genuine messages.' },
    { id: 'companies', value: '52', label: 'Companies', detail: 'Shown with their own logos.' },
    { id: 'channels', value: '3', label: 'Channels', detail: 'Email, calls and sign in pages.' },
    { id: 'levels', value: '20', label: 'Levels', detail: 'From Trainee to Guardian.' },
  ],
  items: [
    {
      id: 'companies',
      title: 'Real companies, real looking messages',
      body: 'Scenarios use the names phishers really borrow, in messages written to read like the real thing.',
    },
    {
      id: 'channels',
      title: 'More than your inbox',
      body: 'Scams also arrive as phone calls you have to listen to and sign in pages you have to inspect. You practice on those too.',
    },
    {
      id: 'adaptive',
      title: 'Adapts to what you miss',
      body: 'Each round of eight aims about half its messages at the red flags you miss most, at a difficulty that follows how you are doing.',
    },
    {
      id: 'progress',
      title: 'XP, levels and achievements',
      body: 'Right answers on new messages earn XP that carries you up the levels, and a wrong one never takes any away. Achievements mark the milestones.',
    },
    {
      id: 'analyzer',
      title: 'Check a message yourself',
      body: 'Paste a suspicious email, text message or link and get a verdict with the evidence behind it. Nothing you paste is stored.',
    },
    {
      id: 'review',
      title: 'Review what you got wrong',
      body: 'Messages you miss in a round come back on your Review list. Get one right and it leaves the list.',
    },
  ],
} as const

export const steps = {
  heading: 'How it works',
  items: [
    {
      title: 'Read the scenario',
      body: 'An email, a phone call or a sign in page, built from the tricks real scams rely on.',
    },
    {
      title: 'Make the call',
      // The minutes are a round's time limit (RoundRules.time_limit in rounds.py), checked by scripts/round-time.test.ts.
      body: 'Decide whether it is phishing or legitimate. No message is timed and speed earns nothing. A round stays open for 30 minutes.',
    },
    {
      title: 'Learn the tells',
      body: 'See each red flag marked in place, with an explanation you can use on the next message.',
    },
  ],
} as const

export const tagline = ['Every scam leaves a trace.', 'Learn to see it before you click.']

/** The prism section: one message goes in, its red flags come out (PrismSection.tsx, prismSample.ts). */
export const prism = {
  heading: 'One message in. Its red flags out.',
  body: 'Every scenario you answer comes apart like this, so you learn the signs that give a scam away.',
}

export const faq = {
  heading: 'Questions, answered',
  items: [
    {
      question: 'Is PhishAI free?',
      answer:
        'Yes. The demo needs no account and creating an account costs nothing. Each account has a daily limit on generated scenarios and message checks.',
    },
    {
      question: 'Do I need an account to try it?',
      answer:
        'No. The demo on this page works without signing in. An account adds adaptive training, the message analyzer and a record of your progress.',
    },
    {
      question: 'Are these real phishing messages?',
      answer:
        'No. Every scenario is written for training. Scenarios can name real companies, because those are the names phishers borrow, but links and addresses are only shown as text, so nothing in a scenario leads anywhere.',
    },
    {
      question: 'Can I click the links in a scenario?',
      answer:
        'No. Links are shown as text so you can inspect them, and sign in pages are pictures of forms. Nothing can be opened or submitted.',
    },
    {
      question: 'What happens to a message I paste into the analyzer?',
      answer:
        'It is checked and then discarded. PhishAI does not store or log what you paste, and it never opens a link you paste.',
    },
    {
      question: 'How does adaptive training choose scenarios?',
      answer:
        'It counts the red flags you miss. New scenarios focus on those warning signs and get harder as your accuracy improves.',
    },
    {
      question: 'Does PhishAI send emails or make calls?',
      answer: 'No. It cannot send email, place calls or host pages. Everything happens on this site.',
    },
    {
      question: 'What do you keep about me?',
      answer:
        'Your email address so you can sign in, and your training answers so your progress can be shown. The privacy page has the details.',
    },
  ],
} as const

export const finalCta = {
  heading: 'Ready to test your instincts?',
  body: 'Start with the demo. It takes a few minutes and needs no account.',
  cta: hero.cta,
}

export const footer = {
  blurb: 'A phishing awareness trainer for email, phone and the web.',
  // Shown on every page, since scenarios on every page can name real companies and show
  // their logos. Simple Icons asks users of its logos to read its disclaimer, which says
  // the logos remain their owners' trademarks; this says so and names the source.
  notice:
    'PhishAI is not affiliated with or endorsed by the companies named in its training scenarios. Their names and logos belong to their owners and appear only to show what an impersonation looks like. Logos come from Simple Icons, and domains and addresses in examples are illustrative.',
}
