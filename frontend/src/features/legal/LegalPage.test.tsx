import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SITE_URL } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { ISSUES_URL, privacy, terms } from './content.ts'

describe('legal pages', () => {
  it('contain no unfilled placeholders', () => {
    expect(JSON.stringify([privacy, terms])).not.toMatch(/\{\{|\}\}/)
  })

  it.each([
    ['/privacy', 'Privacy'],
    ['/terms', 'Terms'],
  ])('%s sends questions to the GitHub issues page and declares its canonical URL', async (path, title) => {
    renderApp(path)
    expect(await screen.findByRole('heading', { level: 1, name: title })).toBeInTheDocument()
    const questions = screen.getByRole('heading', { level: 2, name: 'Questions' }).closest('section')
    if (!questions) throw new Error('The Questions heading is not inside a section.')
    const link = within(questions).getByRole('link', { name: 'open an issue on GitHub' })
    expect(link).toHaveAttribute('href', ISSUES_URL)
    expect(ISSUES_URL).toBe('https://github.com/AmiyaI/PhishAI/issues')
    expect(document.head.querySelector('link[rel="canonical"]')).toHaveAttribute('href', `${SITE_URL}${path}`)
  })
})

describe('terms', () => {
  it('covers the company names, logos and illustrative addresses in scenarios', async () => {
    renderApp('/terms')
    const heading = await screen.findByRole('heading', { level: 2, name: 'Company names and logos' })
    const section = heading.closest('section')
    if (!section) throw new Error('The trademarks heading is not inside a section.')
    expect(section).toHaveTextContent(/not affiliated with or endorsed by/)
    expect(section).toHaveTextContent(/Company logos come from Simple Icons \(simpleicons\.org\)/)
    // As Simple Icons' own DISCLAIMER.md puts it: CC0 covers the collection, not each logo,
    // the trademarks stay with their owners and some brands restrict use. No clearance is implied.
    expect(section).toHaveTextContent(/does not mean every logo in it is CC0/)
    expect(section).toHaveTextContent(/remain their owners’ trademarks, some brands restrict how theirs may be used/)
    expect(section).toHaveTextContent(/not a claim that any company has allowed it/)
    expect(section).toHaveTextContent(/shown by its name only/)
    expect(section).toHaveTextContent(/belong to their owners/)
    expect(section).toHaveTextContent(/illustrative/)
  })
})
