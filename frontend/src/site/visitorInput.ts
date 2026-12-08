// Whether the visitor scrolled the static page themselves before the app replaced it. public/theme-init.js, the first script, notes
// it as an attribute on the document (the app's own listeners do not exist yet while the static page is read); the app reads it at
// its first render and forgets it once that render has committed, so it is never mistaken for the input of a later page.

const ATTRIBUTE = 'data-visitor-input'

/** True when the visitor has scrolled (wheel, touch, pointer or key) in the static page, and the app has not yet taken over. */
export function scrolledBeforeApp(root: Element | undefined = typeof document === 'undefined' ? undefined : document.documentElement): boolean {
  // The build renders the page without a document: nobody has scrolled there.
  return root?.hasAttribute(ATTRIBUTE) ?? false
}

/** Called after the app's first commit: from here on the page's own listeners (useScrollInput) track the visitor. */
export function forgetInputBeforeApp(root: Element = document.documentElement): void {
  root.removeAttribute(ATTRIBUTE)
}
