import type { Progression } from '../../api/types.ts'
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vitest'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL } from '../../test/fixtures.ts'
import { achievements, levelAt, newLearner, regularLearner } from '../../test/progression.ts'
import { renderApp } from '../../test/render.tsx'
import { problem, server } from '../../test/server.ts'

function openProgress() {
  return renderApp('/app/progress', { auth: createFakeAuth({ signedIn: true }) })
}

function serve(body: Progression) {
  server.use(http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json(body)))
}

async function region(name: string) {
  return within(await screen.findByRole('region', { name }))
}

describe('progress page', () => {
  it('shows the loading skeleton with its status label', async () => {
    server.use(http.get(`${API_URL}/v1/me/progression`, () => new Promise<Response>(() => undefined)))
    openProgress()
    expect(await screen.findByRole('status', { name: 'Loading your progress' })).toBeInTheDocument()
  })

  it('shows every section with the learner numbers', async () => {
    openProgress()
    const level = await region('Level')
    expect(level.getByText('Level 3 · Observer')).toBeInTheDocument()
    expect(level.getByText('262 XP in total')).toBeInTheDocument()

    const streak = await region('Daily streak')
    expect(streak.getByText('4 days')).toBeInTheDocument()
    expect(streak.getByText('6 days')).toBeInTheDocument()
    expect(streak.getByText(/Finish a round today to keep your 4 day streak/)).toBeInTheDocument()
    expect(streak.getByText(/freeze for this week is ready/)).toBeInTheDocument()

    const channels = await region('Accuracy by channel')
    expect(channels.getByText('12 of 14 right (86%)')).toBeInTheDocument()
    expect(channels.getByText('Phone call')).toBeInTheDocument()
    expect(channels.getByText('6 of 9 right (67%)')).toBeInTheDocument()
    expect(channels.getByText('8 of 9 right (89%)')).toBeInTheDocument()

    const flags = (await region('Red flags')).getAllByRole('listitem')
    expect(flags[0]).toHaveTextContent('Asks for a one-time code')
    expect(flags[0]).toHaveTextContent('Caught 2 of 5')
    expect(flags).toHaveLength(4)

    const lean = await region('How your calls lean')
    expect(lean.getByText('88%')).toBeInTheDocument()
    expect(lean.getByText('27%')).toBeInTheDocument()
    expect(lean.getByText('Cautious')).toBeInTheDocument()
    expect(lean.getByText(/You lean cautious/)).toBeInTheDocument()
    expect(lean.getByText('Based on your last 32 answers.')).toBeInTheDocument()

    const earned = await region('Achievements')
    expect(earned.getByText('3 of 13 earned')).toBeInTheDocument()
    expect(within(earned.getByRole('list', { name: 'Earned' })).getAllByRole('listitem')).toHaveLength(3)
    expect(within(earned.getByRole('region', { name: 'Still to earn' })).getAllByRole('listitem')).toHaveLength(10)
    expect(earned.getByText('Correctly identify 5 hard legitimate messages in a row.')).toBeInTheDocument()
    expect(document.getElementById('achievements')).toBeInTheDocument()
  })

  it('shelves the earned ones as trophies first, then what is still to earn by group, each a named button with its state', async () => {
    openProgress()
    const shelf = await region('Achievements')
    // regularLearner has First catch, Steady and No overreach: trophies by group, the day streak last.
    expect(shelf.getAllByRole('heading', { level: 3 }).map((heading) => heading.textContent)).toEqual(['Earned', 'Still to earn'])
    const earned = shelf.getByRole('list', { name: 'Earned' })
    expect(within(earned).getAllByRole('button').map((button) => button.textContent)).toEqual(['First catch', 'No overreach', 'Steady'])
    expect(within(earned).getByRole('button', { name: 'First catch' })).toHaveAccessibleDescription('Earned. Skill. Identify a phishing message correctly.')
    const rest = shelf.getByRole('region', { name: 'Still to earn' })
    expect(within(rest).getAllByRole('heading', { level: 4 }).map((heading) => heading.textContent)).toEqual(['Skill', 'Mastery', 'Discovery', 'Consistency'])
    const skill = within(rest).getByRole('list', { name: 'Skill' })
    expect(within(skill).getAllByRole('button').map((button) => button.textContent)).toEqual(['Clean round', 'Level head'])
    expect(within(skill).getByRole('button', { name: 'Level head' })).toHaveAccessibleDescription('Not earned yet. Correctly identify 5 hard legitimate messages in a row.')
    // Comeback is hidden until earned: the shelf says some exist without naming them.
    expect(shelf.getByText('Some achievements appear only once you earn them.')).toBeInTheDocument()
    expect(shelf.queryByText('Comeback')).not.toBeInTheDocument()
  })

  it('opens one achievement in a dialog with its art large, its rule and its state, and closes back to it', async () => {
    const user = userEvent.setup()
    openProgress()
    const shelf = await region('Achievements')
    const trigger = shelf.getByRole('button', { name: 'No overreach' })
    await user.click(trigger)
    const dialog = screen.getByRole('dialog', { name: 'No overreach' })
    expect(dialog).toHaveTextContent('Skill')
    expect(dialog).toHaveTextContent('Finish a round with at least 3 legitimate messages and no false alarms, catching most of the phishing.')
    expect(dialog).toHaveTextContent('Earned')
    expect(dialog.querySelector('.badge-art[data-size="128"][data-state="earned"][data-group="skill"]')).not.toBeNull()
    await user.click(within(dialog).getByRole('button', { name: 'Close' }))
    expect(dialog).not.toHaveAttribute('open')
    expect(dialog).toBeEmptyDOMElement()
    expect(trigger).toHaveFocus()
    // A locked one says so, in words.
    await user.click(shelf.getByRole('button', { name: 'Domain eye' }))
    const locked = screen.getByRole('dialog', { name: 'Domain eye' })
    expect(locked).toHaveTextContent('Not earned yet')
    expect(locked.querySelector('.badge-art[data-state="locked"]')).not.toBeNull()
  })

  it('marks reached, current and ahead bands in the ladder', async () => {
    openProgress()
    const ladder = (await region('Level')).getAllByRole('listitem')
    expect(ladder).toHaveLength(8)
    expect(ladder[0]).toHaveTextContent('Trainee')
    expect(ladder[0]).toHaveTextContent('levels 1 to 2 · from 0 XP')
    expect(ladder[0]).toHaveTextContent('Reached')
    expect(ladder[1]).toHaveTextContent('Observer')
    expect(ladder[1]).toHaveTextContent('You are here')
    expect(ladder[1]).toHaveAttribute('aria-current', 'step')
    expect(ladder[2]).toHaveTextContent('Ahead')
    expect(ladder[7]).toHaveTextContent('Guardian')
    expect(ladder[7]).toHaveTextContent('level 20')
  })

  it('groups red flag categories this build does not know', async () => {
    serve({
      ...regularLearner,
      byCategory: [
        { category: 'future_sign', seen: 2, caught: 1 },
        { category: 'code_request', seen: 5, caught: 2 },
        { category: 'other_future_sign', seen: 3, caught: 3 },
      ],
    })
    openProgress()
    const rows = (await region('Red flags')).getAllByRole('listitem')
    expect(rows).toHaveLength(2)
    // Ordered by what was missed: 3 for code requests, then the 1 across the unknown ones.
    expect(rows[0]).toHaveTextContent('Caught 2 of 5')
    expect(rows[1]).toHaveTextContent('Other warning sign')
    expect(rows[1]).toHaveTextContent('Caught 4 of 5')
  })

  it('hides the certificate achievement and shows Comeback only once earned', async () => {
    openProgress()
    const before = await region('Achievements')
    expect(before.queryByText('Certificate earned')).not.toBeInTheDocument()
    expect(before.queryByText('Comeback')).not.toBeInTheDocument()
  })

  it('shows Comeback when it is earned', async () => {
    serve({ ...regularLearner, achievements: achievements(['first_catch', 'comeback']) })
    openProgress()
    const list = await region('Achievements')
    expect(list.getByText('Comeback')).toBeInTheDocument()
    expect(list.getByText('2 of 14 earned')).toBeInTheDocument()
  })

  it('looks composed for a new learner', async () => {
    serve(newLearner)
    openProgress()
    const level = await region('Level')
    expect(level.getByText('Level 1 · Trainee')).toBeInTheDocument()
    expect(level.getAllByRole('listitem')[0]).toHaveTextContent('You are here')
    const channels = await region('Accuracy by channel')
    expect(channels.getAllByText('Not practised yet')).toHaveLength(3)
    expect(channels.queryByText(/%/)).not.toBeInTheDocument()
    expect((await region('Red flags')).getByText(/show up here after your first round/)).toBeInTheDocument()
    expect((await region('Achievements')).getByText('0 of 13 earned')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Start your first round' })).toHaveAttribute('href', '/app/round')
    expect((await region('How your calls lean')).getByText(/Your lean shows once you have answered both phishing and real messages\./)).toBeInTheDocument()
  })

  it('does not offer a first round to a learner who has played', async () => {
    serve({ ...regularLearner, level: levelAt(regularLearner.totalXp) })
    openProgress()
    await region('Level')
    expect(screen.queryByRole('link', { name: 'Start your first round' })).not.toBeInTheDocument()
  })

  it('shows an error and recovers on try again', async () => {
    server.use(http.get(`${API_URL}/v1/me/progression`, () => problem(500, 'internal_error'), { once: true }))
    openProgress()
    await userEvent.click(await screen.findByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Level 3 · Observer')).toBeInTheDocument()
  })
})
