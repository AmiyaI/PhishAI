// When a public page fails to render, the recovery page owns the head: one title, noindex, and none of the failed page's canonical
// or description, even though the public layout around it survives (the nested route boundary catches the error).
import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { renderApp } from '../test/appRender.tsx'

vi.mock('../features/legal/LegalPage.tsx', () => ({
  LegalPage: () => {
    throw new Error('first render failed')
  },
}))

describe('the head while the recovery page shows', () => {
  it('has exactly one title, the noindex tag, and no canonical or description', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    renderApp('/privacy')
    expect(await screen.findByRole('heading', { level: 1, name: 'This page did not load properly' })).toBeInTheDocument()
    expect(screen.getByRole('banner')).toBeInTheDocument()
    const titles = [...document.head.querySelectorAll('title')].map((title) => title.textContent)
    expect(titles).toEqual(['Something went wrong · PhishAI'])
    expect(document.head.querySelectorAll('meta[name="robots"]')).toHaveLength(1)
    expect(document.head.querySelector('meta[name="robots"]')).toHaveAttribute('content', 'noindex')
    expect(document.head.querySelector('link[rel="canonical"]')).toBeNull()
    expect(document.head.querySelector('meta[name="description"]')).toBeNull()
  })
})
