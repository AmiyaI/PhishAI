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
