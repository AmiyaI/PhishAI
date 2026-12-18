import { createContext, use } from 'react'

/** The site's public origin from VITE_SITE_URL, validated by parseEnv. */
export const SiteUrlContext = createContext<string | null>(null)

export function useSiteUrl(): string {
  const siteUrl = use(SiteUrlContext)
  if (!siteUrl) throw new Error('useSiteUrl must be used inside AppProviders.')
  return siteUrl
}

/** An absolute URL on the site for a path that starts with a slash. */
export function siteHref(siteUrl: string, path: string): string {
  if (!path.startsWith('/')) throw new Error(`Site paths start with a slash: ${path}`)
  return new URL(path, siteUrl).href
}
