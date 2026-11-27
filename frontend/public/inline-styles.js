// Applies the style attributes of a prerendered page (scripts/prerender.ts writes them as
// data-inline-style). The Content-Security-Policy's style-src 'self' blocks a style attribute
// parsed from HTML but allows the same style set through the DOM, which is what React does when it
// renders in the browser. A classic script file loaded right after the page, so the styles are in
// place before the first paint and before the app hydrates.
;(function () {
  for (const element of document.querySelectorAll('[data-inline-style]')) {
    element.style.cssText = element.getAttribute('data-inline-style')
    element.removeAttribute('data-inline-style')
  }
})()
