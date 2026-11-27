import type { ComponentType } from 'react'
import type { BelowTheFold } from './BelowTheFold.tsx'

type Sections = ComponentType<Parameters<typeof BelowTheFold>[0]>

let loaded: Sections | null = null

/**
 * The sections after the hero, as a chunk of their own. A new call fetches it again after a failure. Once
 * it has loaded the component is kept, so a render that wants the sections gets them in that very render:
 * the app preloads them before it replaces the static page (src/app/preload.ts), and a Suspense boundary
 * that only then discovered they had arrived would commit its placeholder in place of the static sections.
 */
export async function loadBelowTheFold(): Promise<{ default: Sections }> {
  const component = (await import('./BelowTheFold.tsx')).BelowTheFold
  loaded = component
  return { default: component }
}

/** The sections' component if it has loaded already, else null. */
export function loadedBelowTheFold(): Sections | null {
  return loaded
}
