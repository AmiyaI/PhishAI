// JSON-LD (schema.org) for the public pages. Every value is text the page shows: the
// name and tagline of the site, the hero sentence, the key feature titles, the FAQ
// questions and answers, the page titles. scripts/seo.test.ts checks that against the
// prerendered HTML, so markup cannot name something the visitor cannot read.
//
// No contact address: the home page does not show one (the privacy page does).
// Types and why (docs/discoverability.md): Organization, WebSite and WebApplication on
// the home page; FAQPage next to the visible FAQ; BreadcrumbList on the legal pages.
// No ratings, reviews, prices other than free, or search action: the site has none.
import { hero, keyFeatures } from '../../features/landing/content.ts'
import { SITE_NAME, type PublicPage } from './pages.ts'
import { siteHref } from './head.ts'

export type JsonLd = Record<string, unknown>

const CONTEXT = 'https://schema.org'

export const organizationId = (siteUrl: string) => `${siteHref(siteUrl, '/')}#organization`
export const websiteId = (siteUrl: string) => `${siteHref(siteUrl, '/')}#website`
export const applicationId = (siteUrl: string) => `${siteHref(siteUrl, '/')}#application`

/** The home page: who publishes the site, the site itself, and the product. */
export function homeGraph(siteUrl: string): JsonLd {
  const home = siteHref(siteUrl, '/')
  return {
    '@context': CONTEXT,
    '@graph': [
      {
        '@type': 'Organization',
        '@id': organizationId(siteUrl),
        name: SITE_NAME,
        url: home,
        logo: { '@type': 'ImageObject', url: siteHref(siteUrl, '/phishlogo.png'), width: 1024, height: 1024 },
      },
      {
        '@type': 'WebSite',
        '@id': websiteId(siteUrl),
        url: home,
        name: SITE_NAME,
        inLanguage: 'en',
        publisher: { '@id': organizationId(siteUrl) },
      },
      {
        '@type': 'WebApplication',
        '@id': applicationId(siteUrl),
        name: SITE_NAME,
        url: home,
        description: hero.subheading,
        applicationCategory: 'EducationalApplication',
        operatingSystem: 'Any',
        inLanguage: 'en',
        isAccessibleForFree: true,
        offers: { '@type': 'Offer', price: 0, priceCurrency: 'USD' },
        featureList: keyFeatures.items.map((item) => item.title),
        publisher: { '@id': organizationId(siteUrl) },
      },
    ],
  }
}

/** The FAQ's questions and answers as the page shows them. */
export function faqPage(items: readonly { question: string; answer: string }[]): JsonLd {
  return {
    '@context': CONTEXT,
    '@type': 'FAQPage',
    mainEntity: items.map((item) => ({
      '@type': 'Question',
      name: item.question,
      acceptedAnswer: { '@type': 'Answer', text: item.answer },
    })),
  }
}

/** Home, then the page: a two item trail for the legal pages. */
export function breadcrumbs(siteUrl: string, page: PublicPage, homeName: string): JsonLd {
  return {
    '@context': CONTEXT,
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: homeName, item: siteHref(siteUrl, '/') },
      { '@type': 'ListItem', position: 2, name: page.title.split(' · ')[0] ?? page.title, item: siteHref(siteUrl, page.path) },
    ],
  }
}

/** The JSON-LD blocks a page carries beyond the FAQ, which sits with the FAQ's own markup. */
export function pageStructuredData(page: PublicPage, siteUrl: string): JsonLd[] {
  if (page.kind === 'landing') return [homeGraph(siteUrl)]
  if (page.kind === 'legal') return [breadcrumbs(siteUrl, page, 'Home')]
  return []
}

/** Serialised for a script element: "<" is escaped so no text can close the element. */
export function jsonLdText(data: JsonLd): string {
  return JSON.stringify(data).replaceAll('<', '\\u003c')
}
