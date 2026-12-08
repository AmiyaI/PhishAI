/**
 * The style an element actually has, as the browser computes it from the stylesheets in the page.
 * A public page's per element styles are classes now, not style attributes (the Content-Security-Policy
 * blocks an attribute parsed from HTML; src/site/styleClass.ts), so a test that checks a brand colour
 * or an index reads what reached the element, through the rule the class names, not the registry of
 * what was asked for.
 */
export function appliedStyle(element: Element | null): CSSStyleDeclaration {
  if (!element) throw new Error('No element to read a style from.')
  return getComputedStyle(element)
}
