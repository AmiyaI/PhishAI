// Why this matters: the landing page's figures and stories about phishing,
// each with the source it comes from. Every figure is one the owner's research
// verified against its primary source (phishai-assets, "Phishing stats and AI
// trends", second pass, recommended list), worded so its meaning survives:
// "reported" losses are complaints, not every crime; "estimated" totals are
// estimates; test and study results say so. stakes.test.ts holds every figure
// to a named, dated https source and keeps the claims the research rules out
// off the page. Nothing here is a claim about PhishAI.

/** Where a figure or story comes from: who published it, when, and the page that shows it. */
export type Source = {
  /** The publisher or report, as a reader would search for it. It is the link's accessible name. */
  name: string
  /** The compact tag shown beside a figure with its year ("Pew, 2025"). */
  short: string
  /** The year the linked page is dated. When a test or survey ran in an earlier year, the name says so. */
  year: number
  url: string
}

/** One figure: the big number, the line that says exactly what it counts, and its sources. */
export type Stat = {
  id: string
  figure: string
  label: string
  sources: readonly Source[]
}

/** One real incident, told in two or three plain sentences. */
export type Story = {
  id: string
  /** Who and when, shown above the title. */
  place: string
  title: string
  /** The one line shown before the story is opened. Only what the body says. */
  summary: string
  /** The full account, shown when the reader opens the story. */
  body: string
  /** What to take from it, when the story has one. */
  lesson?: string
  sources: readonly Source[]
}

const FBI_2025: Source = {
  name: 'FBI Internet Crime Report',
  short: 'FBI',
  year: 2025,
  url: 'https://www.ic3.gov/AnnualReport/Reports/2025_IC3Report.pdf',
}

const PEW_2025: Source = {
  name: 'Pew Research Center survey',
  short: 'Pew',
  year: 2025,
  url: 'https://www.pewresearch.org/internet/2025/07/31/online-scams-and-attacks-in-america-today/',
}

const HEADING_LINES = ["Scams aren't rare.", 'Most American adults say they get one every week.'] as const

export const stakes = {
  heading: HEADING_LINES.join(' '),
  /** The heading, broken where the thought breaks (B5). */
  headingLines: HEADING_LINES,
  intro:
    'Phishing is a scammer pretending to be someone you trust, to get your money or your passwords.',

  /** Four figures picked for range: how often, how much, how fast, and who. */
  stats: [
    {
      id: 'weekly',
      figure: 'Every week',
      label: '68% of American adults say they get scam calls at least weekly. For emails it is 63%, for texts 61%.',
      sources: [PEW_2025],
    },
    {
      id: 'reported-losses',
      figure: '$20.9 billion',
      label: 'Online crime losses reported to the FBI in 2025. Phishing/Spoofing was reported most often: 191,561 complaints.',
      sources: [FBI_2025],
    },
    {
      id: 'speed',
      figure: 'Under 60 seconds',
      label: 'Typical time for people fooled by a phishing test to click and type in their details.',
      sources: [
        {
          name: 'Verizon Data Breach Investigations Report, phishing tests',
          short: 'Verizon',
          year: 2024,
          url: 'https://www.verizon.com/business/resources/Tce/reports/2024-dbir-data-breach-investigations-report.pdf',
        },
      ],
    },
    {
      id: 'everyone',
      figure: '73%',
      label: 'Of American adults have faced an online scam or attack.',
      sources: [PEW_2025],
    },
  ] satisfies readonly Stat[],

  /** The worldwide total: an estimate, which INTERPOL's footnote attributes to the Global Anti-Scam Alliance's 2025 estimate. */
  global: {
    id: 'global',
    figure: '$442 billion',
    label: 'Estimated amount lost to scams and fraud worldwide in 2025.',
    sources: [
      {
        name: 'INTERPOL Global Financial Fraud Threat Assessment, giving the Global Anti-Scam Alliance estimate',
        short: 'INTERPOL',
        year: 2026,
        url: 'https://www.interpol.int/fr/content/download/24272/file/EN%20-%202nd%20INTERPOL%20Global%20Financial%20Fraud%20Threat%20Assessment.pdf',
      },
    ],
  } satisfies Stat,

  /** How AI changed the scam: the same tricks, in a voice and a style you trust. */
  ai: {
    heading: "AI didn't invent the scam. It made it sound like someone you trust.",
    stats: [
      {
        id: 'ai-email',
        figure: '54%',
        label: 'Of people sent a phishing email written entirely by AI in a study, 54% clicked, as many as for human experts.',
        sources: [{ name: 'Heiding et al., study of 101 people', short: 'Heiding et al.', year: 2024, url: 'https://arxiv.org/abs/2412.00586' }],
      },
      {
        id: 'voice',
        figure: '3 seconds',
        label: "Of audio was enough for researchers to make an 85% match of someone's voice.",
        sources: [
          {
            name: 'McAfee Labs blog on its 2023 test',
            short: 'McAfee',
            year: 2024,
            url: 'https://www.mcafee.com/blogs/privacy-identity-protection/artificial-imposters-cybercriminals-turn-to-ai-voice-cloning-for-a-new-breed-of-scam/',
          },
        ],
      },
      {
        id: 'ai-complaints',
        figure: '22,364',
        label: 'Complaints to the FBI in 2025 involved AI, with $893 million in reported losses.',
        sources: [FBI_2025],
      },
    ] satisfies readonly Stat[],
  },

  stories: {
    heading: 'It has already happened',
    items: [
      {
        id: 'arup',
        place: 'Arup, 2024',
        title: 'The $25.6 million video call',
        summary: 'A deepfake video call led an employee to send US$25.6 million.',
        body: "An employee at Arup's Hong Kong office joined a video call with deepfakes of the company's chief financial officer and other staff members. After putting aside his first suspicions, he transferred US$25.6 million (HK$200 million) to the fraudsters over 15 transactions.",
        sources: [{ name: 'Fortune', short: 'Fortune', year: 2024, url: 'https://fortune.com/europe/2024/05/17/arup-deepfake-fraud-scam-victim-hong-kong-25-million-cfo/' }],
      },
      {
        id: 'ferrari',
        place: 'Ferrari, 2024',
        title: 'One question stopped a fake CEO',
        summary: 'A caller sounding like the CEO hung up when asked about a book.',
        body: 'A Ferrari executive got a call from someone who sounded exactly like the CEO, accent and all, asking for help with a secret deal. The executive asked which book the CEO had recently recommended to him, and the caller hung up.',
        lesson: 'A check only the real person could answer beat the AI.',
        sources: [
          {
            name: 'Fortune, reporting Bloomberg',
            short: 'Fortune',
            year: 2024,
            url: 'https://fortune.com/2024/07/27/ferrari-deepfake-attempt-scammer-security-question-ceo-benedetto-vigna-cybersecurity-ai/',
          },
        ],
      },
      {
        id: 'florida',
        place: 'Florida, 2025',
        title: '"Mom, I\'ve been in a crash"',
        summary: 'A voice like her daughter\'s led a mother to pay $15,000 for bail.',
        body: 'Sharon Brightwell got a call from what sounded exactly like her daughter, crying and saying she had caused a car accident. A man then demanded $15,000 for bail, and she paid before she reached her real daughter, who was safe.',
        lesson: 'The FBI suggests families agree on a secret word to check calls like this.',
        sources: [
          {
            name: 'FOX 13 Tampa Bay',
            short: 'FOX 13',
            year: 2025,
            url: 'https://fox13news.com/news/dover-woman-loses-15k-after-scammers-used-artificial-intelligence-impersonate-daughter',
          },
          { name: 'FBI public service announcement', short: 'FBI', year: 2024, url: 'https://www.ic3.gov/PSA/2024/PSA241203' },
        ],
      },
    ] satisfies readonly Story[],
  },

  bridge: {
    body: 'It helps to see what these scams look and sound like before one reaches you.',
    cta: 'See if you can spot one',
  },
}

/** Every figure on the page, in reading order. */
export const allStats: readonly Stat[] = [...stakes.stats, stakes.global, ...stakes.ai.stats]

/** How a source reads in full: "FBI Internet Crime Report, 2025". */
export function sourceLabel(source: Source): string {
  return `${source.name}, ${String(source.year)}`
}

/** The compact tag shown beside a figure: "Pew, 2025". */
export function sourceTag(source: Source): string {
  return `${source.short}, ${String(source.year)}`
}

/** The facts the pinned stage takes one at a time: the four figures, then the worldwide total. */
export const beats: readonly Stat[] = [...stakes.stats, stakes.global]
