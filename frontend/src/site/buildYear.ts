// The year the site was built, for the footer's copyright line. The build defines it (vite.config.ts)
// for the browser bundle and the prerender alike, so the prerendered page and the hydrating render say
// the same; the browser's own year replaces it right after (Footer.tsx). Tests, which have no
// build, use the current year.
declare const __BUILD_YEAR__: number | undefined

export const BUILD_YEAR: number = typeof __BUILD_YEAR__ === 'number' ? __BUILD_YEAR__ : new Date().getFullYear()
