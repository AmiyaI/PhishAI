import { knownStyles } from '../site/styleClass.ts'

/**
 * The style an element's classes give it through styleClass (src/site/styleClass.ts), as a style
 * declaration to read properties from. A page's per element styles are classes now, not style
 * attributes (the Content-Security-Policy blocks one parsed from HTML); the tests that check a
 * brand colour or an index read it here.
 */
export function appliedStyle(element: Element | null): CSSStyleDeclaration {
  if (!element) throw new Error('No element to read a style from.')
  const declared = document.createElement('span').style
  for (const name of element.classList) {
    for (const declaration of (knownStyles.get(name) ?? '').split(';')) {
      const colon = declaration.indexOf(':')
      if (colon > 0) declared.setProperty(declaration.slice(0, colon).trim(), declaration.slice(colon + 1).trim())
    }
  }
  return declared
}
