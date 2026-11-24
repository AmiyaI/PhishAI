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
  /** The publisher or report, as a reader would search for it. */
  name: string
  /** The year of the publication the figure comes from. */
  year: number
  url: string
  /** True when this is the source the one before it quotes: "INTERPOL, 2026, citing the Global Anti-Scam Alliance estimate, 2025". */
  cites?: boolean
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
  body: string
  /** What to take from it, when the story has one. */
  lesson?: string
  sources: readonly Source[]
}

const FBI_2025: Source = {
  name: 'FBI Internet Crime Report',
  year: 2025,
  url: 'https://www.ic3.gov/AnnualReport/Reports/2025_IC3Report.pdf',
}

const PEW_2025: Source = {
  name: 'Pew Research Center survey',
  year: 2025,
  url: 'https://www.pewresearch.org/internet/2025/07/31/online-scams-and-attacks-in-america-today/',
}

const HEADING_LINES = ["Scams aren't rare.", 'For most people,', 'they arrive every week.'] as const

export const stakes = {
  heading: HEADING_LINES.join(' '),
  /** The heading, broken where the thought breaks (B5). */
  headingLines: HEADING_LINES,
  intro:
    'Phishing is when a scammer pretends to be someone you trust, like your bank, your boss or your family, to get your money or your passwords. It comes by email, text, phone call and fake websites.',

  /** Four figures picked for range: how often, how much, how fast, and who. */
  stats: [
    {
      id: 'weekly',
      figure: 'Every week',
      label: 'Most American adults get scam calls (68%), emails (63%) or texts (61%) at least once a week.',
      sources: [PEW_2025],
    },
    {
      id: 'reported-losses',
      figure: '$20.9 billion',
      label: 'Reported lost to online crime in complaints to the FBI in 2025. Phishing was the crime reported most, with 191,561 complaints.',
      sources: [FBI_2025],
    },
    {
      id: 'speed',
      figure: 'Under 60 seconds',
      label: 'How long it typically took people fooled by a test phishing email to click and type in their details.',
      sources: [
        {
          name: 'Verizon Data Breach Investigations Report, phishing tests',
          year: 2024,
          url: 'https://www.verizon.com/business/resources/Tce/reports/2024-dbir-data-breach-investigations-report.pdf',
        },
      ],
    },
    {
      id: 'everyone',
      figure: '73%',
      label: 'Of American adults have faced an online scam or attack. About 1 in 5 have lost money to one.',
      sources: [PEW_2025],
    },
  ] satisfies readonly Stat[],

  /** The worldwide total: an estimate, and INTERPOL's citation of the Global Anti-Scam Alliance's survey. */
  global: {
    id: 'global',
    figure: '$442 billion',
    label: 'Estimated amount lost to scams and fraud worldwide in 2025.',
    sources: [
      {
        name: 'INTERPOL Global Financial Fraud Threat Assessment',
        year: 2026,
        url: 'https://www.interpol.int/fr/content/download/24272/file/EN%20-%202nd%20INTERPOL%20Global%20Financial%20Fraud%20Threat%20Assessment.pdf',
      },
      {
        name: 'Global Anti-Scam Alliance estimate',
        cites: true,
        year: 2025,
        url: 'https://www.feedzai.com/blog/gasa-global-state-of-scams-report/',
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
        label: 'Of people in a study clicked a phishing email written entirely by AI, as many as for emails written by human experts.',
        sources: [{ name: 'Heiding et al., study of 101 people', year: 2024, url: 'https://arxiv.org/abs/2412.00586' }],
      },
      {
        id: 'voice',
        figure: '3 seconds',
        label: "Of audio was enough for researchers to make an 85% match of someone's voice.",
        sources: [
          {
            name: 'McAfee Labs test',
            year: 2023,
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
        title: 'The $25 million video call',
        body: "A finance worker at the engineering firm Arup joined a video call with what looked and sounded like his company's finance chief and coworkers. Every one of them was an AI fake. He made 15 transfers worth about US$25 million before the company found out.",
        sources: [{ name: 'Fortune', year: 2024, url: 'https://fortune.com/europe/2024/05/17/arup-deepfake-fraud-scam-victim-hong-kong-25-million-cfo/' }],
      },
      {
        id: 'ferrari',
        place: 'Ferrari, 2024',
        title: 'One question stopped a fake CEO',
        body: 'A Ferrari executive got a call from someone who sounded exactly like the CEO, accent and all, asking for help with a secret deal. The executive asked which book the CEO had recently recommended to him, and the caller hung up.',
        lesson: 'A check only the real person could answer beat the AI.',
        sources: [
          {
            name: 'Fortune, reporting Bloomberg',
            year: 2024,
            url: 'https://fortune.com/2024/07/27/ferrari-deepfake-attempt-scammer-security-question-ceo-benedetto-vigna-cybersecurity-ai/',
          },
        ],
      },
      {
        id: 'florida',
        place: 'Florida, 2025',
        title: '"Mom, I\'ve been in a crash"',
        body: 'Sharon Brightwell got a call from what sounded exactly like her daughter, crying and saying she had caused a car accident. A man then demanded $15,000 for bail, and she paid before she reached her real daughter, who was safe.',
        lesson: 'The FBI suggests families agree on a secret word to check calls like this.',
        sources: [
          {
            name: 'FOX 13 Tampa Bay',
            year: 2025,
            url: 'https://fox13news.com/news/dover-woman-loses-15k-after-scammers-used-artificial-intelligence-impersonate-daughter',
          },
          { name: 'FBI public service announcement', year: 2024, url: 'https://www.ic3.gov/PSA/2024/PSA241203' },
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

/** How a source reads next to its figure: "FBI Internet Crime Report, 2025", or "citing the ..." for a quoted one. */
export function sourceLabel(source: Source): string {
  return `${source.cites ? 'citing the ' : ''}${source.name}, ${String(source.year)}`
}
