import { act, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { Announcer } from './Announcer.tsx'
import { useAnnouncement, useAnnouncer } from './announce.ts'

function Say({ id, text }: { id: string; text: string }) {
  useAnnouncement(id, text)
  return null
}

/** A button per announcement, so a test says things with the announcer as a screen would. */
function Poster({ posts }: { posts: readonly { key: string; text: string }[] }) {
  const announce = useAnnouncer()
  return (
    <>
      {posts.map((post, index) => (
        <button
          key={post.key + String(index)}
          type="button"
          onClick={() => {
            announce?.(post.key, post.text)
          }}
        >
          {`post ${String(index)}`}
        </button>
      ))}
      <p data-testid="has-announcer">{announce ? 'yes' : 'no'}</p>
    </>
  )
}

function press(name: string) {
  act(() => {
    screen.getByRole('button', { name }).click()
  })
}

describe('the announcer', () => {
  it('is one polite status region for the whole page, which focus never enters', () => {
    render(
      <Announcer>
        <Say id="a" text="Message 1 of 8." />
        <Say id="b" text="" />
      </Announcer>,
    )
    const regions = screen.getAllByRole('status')
    expect(regions).toHaveLength(1)
    expect(regions[0]).toHaveAttribute('aria-live', 'polite')
    expect(regions[0]).not.toHaveAttribute('tabindex')
    expect(regions[0]).toHaveTextContent('Message 1 of 8.')
  })

  it('says each moment once: a repeat of the same key, even with new words, is not said again', () => {
    render(
      <Announcer>
        <Poster
          posts={[
            { key: 'round:1:result', text: 'Correct. +10 XP.' },
            { key: 'round:2:arrival', text: 'Message 3 of 8.' },
            { key: 'round:1:result', text: 'Correct. +10 XP. Again.' },
          ]}
        />
      </Announcer>,
    )
    press('post 0')
    expect(screen.getByRole('status')).toHaveTextContent('Correct. +10 XP.')
    press('post 1')
    press('post 2')
    expect(screen.getByRole('status')).toHaveTextContent('Message 3 of 8.')
  })

  it('reads out a new moment whose words match the last one, by changing the region', () => {
    render(
      <Announcer>
        <Poster
          posts={[
            { key: 'one', text: 'No XP for this one.' },
            { key: 'two', text: 'No XP for this one.' },
          ]}
        />
      </Announcer>,
    )
    press('post 0')
    const first = screen.getByRole('status').textContent
    press('post 1')
    expect(screen.getByRole('status').textContent).not.toBe(first)
    expect(screen.getByRole('status').textContent.trim()).toBe('No XP for this one.')
  })

  it('says nothing for empty words, so a screen whose heading took focus adds nothing over it', () => {
    render(
      <Announcer>
        <Say id="a" text="" />
      </Announcer>,
    )
    expect(screen.getByRole('status')).toHaveTextContent('')
  })

  it('says a screen again when it is shown again later (a new mount), never on a re-render', () => {
    function Toggle() {
      const [shown, setShown] = useState(true)
      const [count, setCount] = useState(0)
      return (
        <>
          {shown && <Say id="panel" text="No round in progress." />}
          <button
            type="button"
            onClick={() => {
              setShown((value) => !value)
            }}
          >
            toggle
          </button>
          <button
            type="button"
            onClick={() => {
              setCount(count + 1)
            }}
          >
            {`render ${String(count)}`}
          </button>
        </>
      )
    }
    render(
      <Announcer>
        <Toggle />
      </Announcer>,
    )
    const region = screen.getByRole('status')
    expect(region).toHaveTextContent('No round in progress.')
    press('render 0')
    expect(region.textContent).toBe('No round in progress.')
    press('toggle')
    press('toggle')
    // Shown again: said again, and the same words change the region, so it is read.
    expect(region.textContent).toBe('No round in progress. ')
  })

  it('is absent outside a page that has one', () => {
    render(<Poster posts={[]} />)
    expect(screen.getByTestId('has-announcer')).toHaveTextContent('no')
  })
})
