/**
 * The signed in app is never listed. React owns this tag like every other head tag: it is there
 * while an app route renders and gone when a public page takes over (Seo.tsx).
 */
export function NoIndex() {
  return <meta name="robots" content="noindex, nofollow" />
}
