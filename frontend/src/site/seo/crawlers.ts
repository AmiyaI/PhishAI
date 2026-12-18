// Which crawlers the production site names in robots.txt, and why. This is the one list:
// robots.txt is generated from it (files.ts) and docs/discoverability.md is checked
// against it (scripts/seo.test.ts). Purposes and robots.txt behaviour are from each
// operator's own documentation, read on the date in docs/discoverability.md.
//
// Policy: PhishAI wants to be found and cited by search engines and AI assistants, so the
// search, answer and assistant fetchers are allowed, and so are the training crawlers
// (what the site publishes is marketing copy and legal pages, no learner data lives on a
// crawlable page). The one exception is a crawler whose operator publishes nothing we
// can rely on. Allowing a bot never opens the signed in app: every group disallows /app.

export type CrawlerPurpose = 'search' | 'assistant' | 'training' | 'training-opt-out token'

export type Crawler = {
  /** The robots.txt product token. */
  agent: string
  operator: string
  purpose: CrawlerPurpose
  allow: boolean
  /** Why, in one sentence. */
  reason: string
  /** Operator documentation. */
  docs: string
}

export const CRAWLERS: readonly Crawler[] = [
  {
    agent: 'OAI-SearchBot',
    operator: 'OpenAI',
    purpose: 'search',
    allow: true,
    reason: 'Lists the site in ChatGPT search results; OpenAI says to allow it to appear there.',
    docs: 'https://developers.openai.com/api/docs/bots',
  },
  {
    agent: 'ChatGPT-User',
    operator: 'OpenAI',
    purpose: 'assistant',
    allow: true,
    reason: 'Fetches a page when a ChatGPT user asks for it; OpenAI notes robots.txt may not apply to these visits.',
    docs: 'https://developers.openai.com/api/docs/bots',
  },
  {
    agent: 'GPTBot',
    operator: 'OpenAI',
    purpose: 'training',
    allow: true,
    reason: 'Lets OpenAI models learn what PhishAI is; the pages are public marketing copy.',
    docs: 'https://developers.openai.com/api/docs/bots',
  },
  {
    agent: 'Claude-SearchBot',
    operator: 'Anthropic',
    purpose: 'search',
    allow: true,
    reason: 'Indexes pages for Claude search answers.',
    docs: 'https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler',
  },
  {
    agent: 'Claude-User',
    operator: 'Anthropic',
    purpose: 'assistant',
    allow: true,
    reason: 'Fetches a page when a Claude user asks for it.',
    docs: 'https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler',
  },
  {
    agent: 'ClaudeBot',
    operator: 'Anthropic',
    purpose: 'training',
    allow: true,
    reason: 'Lets Claude models learn what PhishAI is; the pages are public marketing copy.',
    docs: 'https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler',
  },
  {
    agent: 'PerplexityBot',
    operator: 'Perplexity',
    purpose: 'search',
    allow: true,
    reason: 'Lists the site in Perplexity answers; Perplexity says it is not used for training.',
    docs: 'https://docs.perplexity.ai/guides/bots',
  },
  {
    agent: 'Perplexity-User',
    operator: 'Perplexity',
    purpose: 'assistant',
    allow: true,
    reason: 'Fetches a page when a Perplexity user asks for it; Perplexity says it generally ignores robots.txt.',
    docs: 'https://docs.perplexity.ai/guides/bots',
  },
  {
    agent: 'Google-Extended',
    operator: 'Google',
    purpose: 'training-opt-out token',
    allow: true,
    reason: 'A token only: it controls use for Gemini training and grounding and has no effect on Google Search ranking or AI Overviews.',
    docs: 'https://developers.google.com/search/docs/crawling-indexing/overview-google-crawlers',
  },
  {
    agent: 'Applebot',
    operator: 'Apple',
    purpose: 'search',
    allow: true,
    reason: 'Powers Siri, Spotlight and Safari suggestions.',
    docs: 'https://support.apple.com/en-us/119829',
  },
  {
    agent: 'Applebot-Extended',
    operator: 'Apple',
    purpose: 'training-opt-out token',
    allow: true,
    reason: 'A token only: it controls use of Applebot-crawled pages for Apple model training.',
    docs: 'https://support.apple.com/en-us/119829',
  },
  {
    agent: 'DuckAssistBot',
    operator: 'DuckDuckGo',
    purpose: 'assistant',
    allow: true,
    reason: 'Real time answers in DuckDuckGo; not used for training.',
    docs: 'https://duckduckgo.com/duckduckgo-help-pages/results/duckassistbot',
  },
  {
    agent: 'Amazonbot',
    operator: 'Amazon',
    purpose: 'training',
    allow: true,
    reason: 'Improves Amazon services such as Alexa answers.',
    docs: 'https://developer.amazon.com/amazonbot',
  },
  {
    agent: 'CCBot',
    operator: 'Common Crawl',
    purpose: 'training',
    allow: true,
    reason: 'The public web archive many models and search tools are built on.',
    docs: 'https://commoncrawl.org/ccbot',
  },
  {
    agent: 'Meta-ExternalAgent',
    operator: 'Meta',
    purpose: 'training',
    allow: true,
    reason: 'Lets Meta AI learn what PhishAI is; the pages are public marketing copy. (Link previews on Facebook and Instagram use facebookexternalhit, which robots.txt does not block here.)',
    docs: 'https://developers.facebook.com/docs/sharing/webmasters/web-crawlers',
  },
  {
    agent: 'Bytespider',
    operator: 'ByteDance',
    purpose: 'training',
    allow: false,
    reason: 'No operator documentation of its purpose or robots.txt behaviour could be found, so it gets no access.',
    docs: 'https://www.bytedance.com/',
  },
]

/** The app: signed in pages, never useful to a crawler. */
export const BLOCKED_PATHS = ['/app/', '/app$'] as const
