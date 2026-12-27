import type { GuideSlug } from './list.ts'
import { GUIDE_MODULES } from './modules.ts'

/** What the router asks for (src/app/routes.tsx): the page with its text already in it. */
export async function loadGuide(slug: GuideSlug) {
  const [{ guidePage }, { guide }] = await Promise.all([import('./guideRoute.tsx'), GUIDE_MODULES[slug]()])
  return { Component: guidePage(guide) }
}
