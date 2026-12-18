/**
 * The page's own Content-Security-Policy for media, delivered in a meta element
 * the build adds to index.html. customHttp.yml cannot hold deployment values,
 * so its media-src admits any S3 bucket in the region; browsers enforce every
 * policy a page has, so this one narrows media to the site and the exact audio
 * bucket origins from the build environment.
 */
export function mediaPolicy(audioMediaOrigins: readonly string[]): string {
  return ['media-src', "'self'", ...audioMediaOrigins].join(' ')
}

/** Until the environment is known to be valid, media may come from the site only. */
export const SITE_ONLY_MEDIA_POLICY = mediaPolicy([])
