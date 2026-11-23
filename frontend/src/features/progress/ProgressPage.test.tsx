import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { describe, expect, it } from 'vitest'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL, emptyProgress } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { deferred } from '../../test/deferred.ts'
import { problem, server } from '../../test/server.ts'

function openProgress() {
  return renderApp('/app/progress', { auth: createFakeAuth({ signedIn: true }) })
}

describe('progress', () => {
  it('shows totals, accuracy by channel, weakest indicators and recent attempts', async () => {
    openProgress()
    const totals = await screen.findByRole('region', { name: 'Totals' })
    expect(within(totals).getByText('23')).toBeInTheDocument()
    expect(within(totals).getByText('74%')).toBeInTheDocument()
    expect(within(totals).getByText('4')).toBeInTheDocument()

    const channels = screen.getByRole('region', { name: 'Accuracy by channel' })
    const rows = within(channels).getAllByRole('listitem')
    expect(rows[0]).toHaveTextContent('Email')
    expect(rows[0]).toHaveTextContent('9 of 11 correct')
    expect(rows[0]).toHaveTextContent('82%')
    expect(rows[0]).toHaveTextContent('Level 3 of 5')
    expect(rows[1]).toHaveTextContent('4 of 7 correct')

    const weakest = within(screen.getByRole('region', { name: 'Weakest warning signs' })).getAllByRole('listitem')
    expect(weakest[0]).toHaveTextContent('Lookalike domain')
    expect(weakest[0]).toHaveTextContent('Missed 4 of 9')

    const recent = screen.getByRole('table', { name: 'Recent attempts' })
    const recentRows = within(recent).getAllByRole('row').slice(1)
    expect(recentRows).toHaveLength(2)
    expect(recentRows[0]).toHaveTextContent('Email')
    expect(recentRows[0]).toHaveTextContent('Correct')
    expect(recentRows[1]).toHaveTextContent('Phone call')
    expect(recentRows[1]).toHaveTextContent('Missed')
  })

  it('shows a getting started view before the first attempt', async () => {
    server.use(http.get(`${API_URL}/v1/me/progress`, () => HttpResponse.json(emptyProgress)))
    openProgress()
    expect(await screen.findByRole('heading', { name: 'No attempts yet' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Start training' })).toHaveAttribute('href', '/app/train')
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('shows a skeleton while loading', async () => {
    const gate = deferred()
    server.use(
      http.get(`${API_URL}/v1/me/progress`, async () => {
        await gate.promise
        return HttpResponse.json(emptyProgress)
      }),
    )
    openProgress()
    expect(await screen.findByRole('status', { name: 'Loading your progress' })).toBeInTheDocument()
    gate.release()
    expect(await screen.findByRole('heading', { name: 'No attempts yet' })).toBeInTheDocument()
  })

  it('explains a failed load and retries', async () => {
    let fail = true
    server.use(
      http.get(`${API_URL}/v1/me/progress`, () => (fail ? problem(500, 'internal_error') : HttpResponse.json(emptyProgress))),
    )
    openProgress()
    expect(await screen.findByRole('alert')).toHaveTextContent('Your progress did not load.')
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'No attempts yet' })).toBeInTheDocument()
  })
})
