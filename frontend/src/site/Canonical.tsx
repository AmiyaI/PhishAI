import { siteHref, useSiteUrl } from './siteUrl.ts'

/** The page's canonical URL. React hoists the link into the document head. */
export function Canonical({ path }: { path: string }) {
  return <link rel="canonical" href={siteHref(useSiteUrl(), path)} />
}
