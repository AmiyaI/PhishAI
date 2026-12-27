// The head tags of a page, as data. React renders them while the site runs (Seo.tsx) and
// the build writes the same list into each prerendered file (scripts/prerender.ts), so a
// crawler that runs no script and a browser see one thing.
import { APP_PAGE, NOT_FOUND_PAGE, SHARE_IMAGE, SHARE_IMAGE_ALT, SITE_NAME, isIndexable, pageContent, shareImage, type PublicPage, type SiteMode } from './pages.ts'

export type HeadTag =
  | { tag: 'title'; text: string }
  | { tag: 'meta'; attrs: Record<string, string> }
  | { tag: 'link'; attrs: Record<string, string> }

export type HeadInput = { title: string; description: string; path: string | null; indexable: boolean; article?: boolean; image?: { path: string; alt: string } }

export function siteHref(siteUrl: string, path: string): string {
  return new URL(path, siteUrl).href
}

export function headInput(page: PublicPage, site: SiteMode): HeadInput {
  return { ...pageContent(page, site), path: page.path, indexable: isIndexable(page, site), article: page.kind === 'guide', image: shareImage(page) }
}

export const NOT_FOUND_INPUT: HeadInput = { ...NOT_FOUND_PAGE, path: null, indexable: false }
export const APP_INPUT: HeadInput = { title: APP_PAGE.title, description: APP_PAGE.description, path: null, indexable: false }

/**
 * The tags, in a fixed order. A page that may not be listed has no canonical (it is not a
 * duplicate of anything) and says `noindex, nofollow`; a listed page says nothing about
 * robots, because `index, follow` is the default.
 */
export function headTags(input: HeadInput, siteUrl: string): HeadTag[] {
  const tags: HeadTag[] = [
    { tag: 'title', text: input.title },
    { tag: 'meta', attrs: { name: 'description', content: input.description } },
  ]
  if (!input.indexable) tags.push({ tag: 'meta', attrs: { name: 'robots', content: 'noindex, nofollow' } })
  if (input.path !== null && input.indexable) {
    const url = siteHref(siteUrl, input.path)
    const { path, alt } = input.image ?? { path: SHARE_IMAGE.path, alt: SHARE_IMAGE_ALT }
    const image = siteHref(siteUrl, path)
    tags.push(
      { tag: 'link', attrs: { rel: 'canonical', href: url } },
      { tag: 'meta', attrs: { property: 'og:type', content: input.article ? 'article' : 'website' } },
      { tag: 'meta', attrs: { property: 'og:site_name', content: SITE_NAME } },
      { tag: 'meta', attrs: { property: 'og:locale', content: 'en_US' } },
      { tag: 'meta', attrs: { property: 'og:url', content: url } },
      { tag: 'meta', attrs: { property: 'og:title', content: input.title } },
      { tag: 'meta', attrs: { property: 'og:description', content: input.description } },
      { tag: 'meta', attrs: { property: 'og:image', content: image } },
      { tag: 'meta', attrs: { property: 'og:image:type', content: SHARE_IMAGE.type } },
      { tag: 'meta', attrs: { property: 'og:image:width', content: String(SHARE_IMAGE.width) } },
      { tag: 'meta', attrs: { property: 'og:image:height', content: String(SHARE_IMAGE.height) } },
      { tag: 'meta', attrs: { property: 'og:image:alt', content: alt } },
      { tag: 'meta', attrs: { name: 'twitter:card', content: 'summary_large_image' } },
      { tag: 'meta', attrs: { name: 'twitter:title', content: input.title } },
      { tag: 'meta', attrs: { name: 'twitter:description', content: input.description } },
      { tag: 'meta', attrs: { name: 'twitter:image', content: image } },
      { tag: 'meta', attrs: { name: 'twitter:image:alt', content: alt } },
    )
  }
  return tags
}

const escapeText = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
const escapeAttr = (text: string) => escapeText(text).replaceAll('"', '&quot;')

/** One tag as HTML, for the prerendered files. */
export function tagHtml(tag: HeadTag, extra: Record<string, string> = {}): string {
  if (tag.tag === 'title') return `<title${Object.keys(extra).map((name) => ` ${name}`).join('')}>${escapeText(tag.text)}</title>`
  const attrs = Object.entries({ ...tag.attrs, ...extra })
    .map(([name, value]) => `${name}="${escapeAttr(value)}"`)
    .join(' ')
  return `<${tag.tag} ${attrs} />`
}
