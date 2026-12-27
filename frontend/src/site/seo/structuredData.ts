// JSON-LD (schema.org) for the public pages. Every value is text the page shows: the
// name and tagline of the site, the hero sentence, the key feature titles, the FAQ
// questions and answers, the page titles. scripts/seo.test.ts checks that against the
// prerendered HTML, so markup cannot name something the visitor cannot read.
//
// No contact address: the home page does not show one (the privacy page does).
// Types and why (docs/discoverability.md): Organization, WebSite and WebApplication on
// the home page; FAQPage next to a visible FAQ; WebApplication on the link checker; Article on
// a guide; BreadcrumbList on every page that shows one, and on the legal pages.
// No ratings, reviews, prices other than free, or search action: the site has none.
import { hero, keyFeatures } from '../../features/landing/content.ts'
import { CHECK_PATH, PUBLIC_PAGES, SITE_NAME, pageName, type PublicPage } from './pages.ts'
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

/** The trail to the page: home, the list it belongs to if any, then the page by its short name. */
export function breadcrumbs(siteUrl: string, page: PublicPage, homeName: string): JsonLd {
  const parent = page.kind === 'guide' ? PUBLIC_PAGES.filter((candidate) => candidate.kind === 'guides') : []
  const trail = [{ name: homeName, path: '/' }, ...[...parent, page].map((step) => ({ name: pageName(step), path: step.path }))]
  return {
    '@context': CONTEXT,
    '@type': 'BreadcrumbList',
    itemListElement: trail.map((step, index) => ({ '@type': 'ListItem', position: index + 1, name: step.name, item: siteHref(siteUrl, step.path) })),
  }
}

/** The link checker, rendered with the page that shows its name and what it does (CheckPage.tsx). */
export function checkerApplication(siteUrl: string, name: string, description: string): JsonLd {
  return {
    '@context': CONTEXT,
    '@type': 'WebApplication',
    name,
    description,
    url: siteHref(siteUrl, CHECK_PATH),
    applicationCategory: 'SecurityApplication',
    operatingSystem: 'Any',
    inLanguage: 'en',
    isAccessibleForFree: true,
    offers: { '@type': 'Offer', price: 0, priceCurrency: 'USD' },
    publisher: { '@type': 'Organization', '@id': organizationId(siteUrl), name: SITE_NAME, url: siteHref(siteUrl, '/') },
  }
}

/** A guide: who wrote it, when, and when it last really changed. The page shows the same (GuidePage.tsx). */
export function article(siteUrl: string, guide: { path: string; title: string; description: string; published: string; modified: string }): JsonLd {
  const organization = { '@type': 'Organization', '@id': organizationId(siteUrl), name: SITE_NAME, url: siteHref(siteUrl, '/') }
  return {
    '@context': CONTEXT,
    '@type': 'Article',
    headline: guide.title,
    description: guide.description,
    image: siteHref(siteUrl, `/brand/share${guide.path}.png`),
    datePublished: guide.published,
    dateModified: guide.modified,
    inLanguage: 'en',
    isAccessibleForFree: true,
    mainEntityOfPage: siteHref(siteUrl, guide.path),
    author: organization,
    publisher: organization,
  }
}

/** The JSON-LD blocks a page carries beyond those that sit with their own content (the FAQs, the checker, a guide). */
export function pageStructuredData(page: PublicPage, siteUrl: string): JsonLd[] {
  if (page.kind === 'landing') return [homeGraph(siteUrl)]
  return page.kind === 'account' ? [] : [breadcrumbs(siteUrl, page, 'Home')]
}

/** Serialised for a script element: "<" is escaped so no text can close the element. */
export function jsonLdText(data: JsonLd): string {
  return JSON.stringify(data).replaceAll('<', '\\u003c')
}
