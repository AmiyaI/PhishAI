import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { renderApp } from '../../test/render.tsx'
import { businessPages } from '../business/content.ts'
import { TEAMS_OPEN_DESCRIPTION } from '../business/list.ts'
import { recordPreview } from '../business/previews.ts'
import { terms } from '../legal/content.ts'
import { teamFeature } from './feature.ts'
import { TEAM_FIRM_PAGE, TEAM_PICTURE_NOTE, TEAM_TERMS } from './firmPage.ts'

describe('the public page about teams', () => {
  it('says that teams are open, where the environment has them', async () => {
    renderApp('/teams', { team: teamFeature })
    const heading = await screen.findByRole('heading', { level: 1, name: TEAM_FIRM_PAGE.title })
    expect(heading.closest('header')).toHaveTextContent(TEAM_FIRM_PAGE.status)
    expect(screen.getByRole('link', { name: 'Create your team' })).toHaveAttribute('href', '/app/team')
    expect(screen.getAllByText(TEAM_PICTURE_NOTE)).toHaveLength(2)
    expect(document.head.querySelector('meta[name="description"]')).toHaveAttribute('content', TEAMS_OPEN_DESCRIPTION)
    expect(document.body).not.toHaveTextContent(/not available yet|is planned|planned to look/)
  })

  it('says that they are not, where it has none', async () => {
    renderApp('/teams')
    const heading = await screen.findByRole('heading', { level: 1, name: businessPages.teams.title })
    expect(heading.closest('header')).toHaveTextContent('not available yet')
    expect(screen.queryByRole('link', { name: 'Create your team' })).not.toBeInTheDocument()
    expect(screen.getByText(recordPreview.note)).toBeInTheDocument()
  })

  it('leaves the other page for firms as it is', async () => {
    renderApp('/brand-watch', { team: teamFeature })
    expect(await screen.findByRole('heading', { level: 1, name: businessPages['brand-watch'].title })).toBeInTheDocument()
  })
})

describe('the terms', () => {
  it('have a part about teams only where there are teams', async () => {
    const { unmount } = renderApp('/terms', { team: teamFeature })
    await screen.findByRole('heading', { level: 2, name: TEAM_TERMS.heading })
    const headings = screen.getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent)
    expect(headings).toEqual(terms.sections.flatMap(({ heading }) => (heading === 'Daily limits' ? [heading, TEAM_TERMS.heading] : [heading])))
    unmount()
    renderApp('/terms')
    await screen.findByRole('heading', { level: 1, name: 'Terms' })
    expect(screen.queryByRole('heading', { name: TEAM_TERMS.heading })).not.toBeInTheDocument()
  })
})
