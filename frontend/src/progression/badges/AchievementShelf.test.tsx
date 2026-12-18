import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { placeFocus } from '../../components/focusHandoff.ts'
import { achievements } from '../../test/progression.ts'
import { AchievementShelf } from './AchievementShelf.tsx'

// The app's own focus moves, counted (each runs the real one).
vi.mock('../../components/focusHandoff.ts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../components/focusHandoff.ts')>()
  return { ...actual, placeFocus: vi.fn(actual.placeFocus) }
})
const placeFocusSpy = vi.mocked(placeFocus)
const realPlaceFocus = placeFocusSpy.getMockImplementation() ?? (() => false)

/** The words a sighted learner sees: the descriptions kept for screen readers (`hidden`) are left out. */
const VISIBLE = { ignore: '[hidden], script, style' }

afterEach(() => {
  document.body.style.overflow = ''
})

describe('the achievement shelf', () => {
  it('heads the shelf with the count and one segment per achievement, the earned ones lit', () => {
    const { container } = render(<AchievementShelf achievements={achievements(['first_catch', 'steady', 'no_overreach'])} />)
    expect(screen.getByText('3 of 14 earned')).toBeInTheDocument()
    const segments = container.querySelectorAll('.achievement-segment')
    expect(segments).toHaveLength(14)
    expect(container.querySelectorAll('.achievement-segment[data-lit]')).toHaveLength(3)
    // The row repeats the count in pictures: a screen reader hears the words only.
    expect(container.querySelector('.achievement-segments')).toHaveAttribute('aria-hidden', 'true')
  })

  it('shows the earned ones first, as a grid of buttons with their art, name and group, the day streaks last', () => {
    render(<AchievementShelf achievements={achievements(['steady', 'first_catch', 'reporter', 'no_overreach'])} />)
    const earned = screen.getByRole('list', { name: 'Earned' })
    const tiles = within(earned).getAllByRole('button')
    expect(tiles.map((tile) => tile.textContent)).toEqual(['First catch', 'No overreach', 'Reporter', 'Steady'])
    // Each tile: the badge at 64 with its light, its name, its group as a caption.
    const first = within(earned).getAllByRole('listitem')[0]
    expect(first?.querySelector('.badge-art[data-size="64"][data-state="earned"][data-group="skill"]')).not.toBeNull()
    expect(first).toHaveTextContent('Skill')
    expect(tiles[0]).toHaveAccessibleDescription('Earned. Skill. Identify a phishing message correctly.')
    expect(tiles[0]).toHaveAttribute('aria-haspopup', 'dialog')
    // Keyboard order: the earned ones come before anything still to earn.
    const all = screen.getAllByRole('button')
    expect(Math.max(...tiles.map((tile) => all.indexOf(tile)))).toBeLessThan(all.indexOf(screen.getByRole('button', { name: 'Clean round' })))
  })

  it('lists what is still to earn by group, each with its rule, saying “Not earned yet” once', () => {
    render(<AchievementShelf achievements={achievements(['first_catch'])} />)
    const rest = screen.getByRole('region', { name: 'Still to earn' })
    expect(within(rest).getAllByRole('heading', { level: 4 }).map((heading) => heading.textContent)).toEqual(['Skill', 'Mastery', 'Discovery', 'Consistency'])
    const skill = within(rest).getByRole('list', { name: 'Skill' })
    expect(within(skill).getAllByRole('button').map((button) => button.textContent)).toEqual(['Clean round', 'Level head', 'No overreach'])
    // Every rule is on screen; the state is said once for the section, not on every row.
    expect(within(skill).getByText('Answer every item in a full round correctly.', VISIBLE)).toBeInTheDocument()
    expect(within(rest).queryAllByText('Not earned yet', VISIBLE)).toHaveLength(0)
    expect(within(rest).getByText('Not earned yet. Each one says what earns it.', VISIBLE)).toBeInTheDocument()
    // A screen reader still hears the state and the rule with each one.
    expect(within(skill).getByRole('button', { name: 'Level head' })).toHaveAccessibleDescription(/^Not earned yet\. /)
    // Locked art at 40, calm.
    expect(skill.querySelectorAll('.badge-art[data-size="40"][data-state="locked"]')).toHaveLength(3)
  })

  it('says one quiet line when nothing is earned yet, with no placeholder trophies', () => {
    const { container } = render(<AchievementShelf achievements={achievements([])} />)
    expect(screen.getByText('Badges you earn collect here.')).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Earned' })).toBeNull()
    expect(container.querySelectorAll('.badge-art[data-state="earned"]')).toHaveLength(0)
  })

  it('says hidden achievements exist without naming or drawing them, and stops once all are found', () => {
    const { container, rerender } = render(<AchievementShelf achievements={achievements(['first_catch'])} />)
    expect(screen.getByText('Some achievements appear only once you earn them.')).toBeInTheDocument()
    expect(screen.queryByText('Comeback')).toBeNull()
    expect(container.querySelectorAll('.badge-art')).toHaveLength(14)
    rerender(<AchievementShelf achievements={achievements(['first_catch', 'comeback'])} />)
    expect(screen.queryByText('Some achievements appear only once you earn them.')).toBeNull()
  })
})

describe('the achievement detail', () => {
  it('reads its name, rule and state on open, holds the page still, and Close returns to the tile once', async () => {
    const user = userEvent.setup()
    const { unmount } = render(<AchievementShelf achievements={achievements(['no_overreach'])} />)
    const tile = screen.getByRole('button', { name: 'No overreach' })
    await user.click(tile)
    const dialog = screen.getByRole('dialog', { name: 'No overreach' })
    expect(dialog).toHaveAccessibleDescription('Finish a round with at least 3 legitimate messages and no false alarms, catching most of the phishing. Earned')
    expect(dialog.querySelector('.badge-art[data-size="128"][data-state="earned"]')).not.toBeNull()
    expect(document.body.style.overflow).toBe('hidden')
    placeFocusSpy.mockClear()
    await user.click(within(dialog).getByRole('button', { name: 'Close' }))
    expect(dialog).not.toHaveAttribute('open')
    expect(tile).toHaveFocus()
    // The app's own close ran once: focus was handed back once, to the tile, not twice (Codex's verification of #33: counting the dialog's native close events could not tell).
    expect(placeFocusSpy).toHaveBeenCalledTimes(1)
    expect(placeFocusSpy).toHaveBeenCalledWith(tile)
    expect(document.body.style.overflow).toBe('')
    // Unmounted while open (the learner navigates away), it still lets the page scroll again.
    await user.click(screen.getByRole('button', { name: 'Level head' }))
    expect(screen.getByRole('dialog', { name: 'Level head' })).toHaveAccessibleDescription(/Not earned yet$/)
    expect(document.body.style.overflow).toBe('hidden')
    unmount()
    expect(document.body.style.overflow).toBe('')
  })

  it('follows a refresh while open: a locked one earned meanwhile says so, and closing returns to its new trophy (Codex’s verification of #33)', async () => {
    const user = userEvent.setup()
    const { rerender } = render(<AchievementShelf achievements={achievements(['first_catch'])} />)
    await user.click(screen.getByRole('button', { name: 'Level head' }))
    const dialog = screen.getByRole('dialog', { name: 'Level head' })
    expect(dialog).toHaveAccessibleDescription(/Not earned yet$/)
    // The data refreshes with Level head earned: the row it opened from is replaced by a trophy.
    rerender(<AchievementShelf achievements={achievements(['first_catch', 'level_head'])} />)
    expect(dialog).toHaveAttribute('open')
    expect(dialog).toHaveAccessibleDescription(/Earned$/)
    expect(within(dialog).queryByText('Not earned yet')).toBeNull()
    expect(dialog.querySelector('.badge-art[data-state="earned"]')).not.toBeNull()
    // The page stays held still through the refresh.
    expect(document.body.style.overflow).toBe('hidden')
    // Focus goes back only once the page was let go and put back, so putting it back cannot scroll the new trophy away (e2e/scroll-lock.spec.ts sees it in view).
    const heldWhenFocused: string[] = []
    placeFocusSpy.mockImplementationOnce((target) => {
      heldWhenFocused.push(document.body.style.overflow)
      return realPlaceFocus(target)
    })
    await user.click(within(dialog).getByRole('button', { name: 'Close' }))
    expect(heldWhenFocused).toEqual([''])
    const trophy = within(screen.getByRole('list', { name: 'Earned' })).getByRole('button', { name: 'Level head' })
    expect(trophy).toHaveFocus()
    expect(document.body.style.overflow).toBe('')
  })

  it('closes when its achievement is gone after a refresh, and hands focus to the shelf’s heading, never to the page', async () => {
    const user = userEvent.setup()
    const all = achievements(['first_catch'])
    const { rerender } = render(<AchievementShelf achievements={all} />)
    await user.click(screen.getByRole('button', { name: 'Level head' }))
    const dialog = screen.getByRole('dialog', { name: 'Level head' })
    expect(dialog).toHaveAttribute('open')
    // As it closes it still says what it said, its name and its Close button, never blank and nameless first (the independent review of #38).
    let asItCloses = ''
    dialog.addEventListener('close', () => {
      asItCloses = dialog.querySelector('h2')?.textContent ?? 'blank'
    })
    rerender(<AchievementShelf achievements={all.filter((entry) => entry.id !== 'level_head')} />)
    expect(asItCloses).toBe('Level head')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByRole('heading', { level: 3, name: 'Earned' })).toHaveFocus()
    expect(document.activeElement).not.toBe(document.body)
    expect(document.body.style.overflow).toBe('')
  })
})
