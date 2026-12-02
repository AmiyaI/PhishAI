import { act, render } from '@testing-library/react'
import { createElement } from 'react'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fragmentId, useScrollInput, useSettledScroll } from './settledScroll.ts'

describe('fragmentId', () => {
  it('decodes the id an address fragment names', () => {
    expect(fragmentId('#demo')).toBe('demo')
    expect(fragmentId('#how-it-works')).toBe('how-it-works')
    expect(fragmentId('#caf%C3%A9')).toBe('café')
  })

  it('names nothing for an empty fragment', () => {
    expect(fragmentId('')).toBeNull()
    expect(fragmentId('#')).toBeNull()
  })

  it('looks up a malformed fragment as written instead of throwing', () => {
    expect(fragmentId('#%')).toBe('%')
    expect(fragmentId('#%E0%A4%A')).toBe('%E0%A4%A')
  })
})

/** Runs a hook inside a route, as the landing page does. */
function inRoute<T>(path: string, useHook: () => T) {
  const result: { current: T | undefined } = { current: undefined }
  function Probe() {
    result.current = useHook()
    return null
  }
  const router = createMemoryRouter([{ path: '*', element: createElement(Probe) }], { initialEntries: [path] })
  render(createElement(RouterProvider, { router }))
  return { router, result }
}

describe('useScrollInput', () => {
  it('notes scrolling done by the visitor from the moment the page mounts, and starts over on a navigation', async () => {
    const { router, result } = inRoute('/', useScrollInput)
    expect(result.current?.current).toBe(false)
    act(() => {
      window.dispatchEvent(new Event('wheel'))
    })
    expect(result.current?.current).toBe(true)
    await act(async () => {
      await router.navigate('/#demo')
    })
    expect(result.current?.current).toBe(false)
  })

  it('starts as scrolled when the visitor scrolled the static page before the app replaced it, until a navigation', async () => {
    document.documentElement.setAttribute('data-visitor-input', '')
    try {
      const { router, result } = inRoute('/', useScrollInput)
      expect(result.current?.current).toBe(true)
      await act(async () => {
        await router.navigate('/#demo')
      })
      expect(result.current?.current).toBe(false)
    } finally {
      document.documentElement.removeAttribute('data-visitor-input')
    }
  })
})

describe('useScrollInput when the visitor scrolls between the first render and its commit', () => {
  it('is scrolled at the commit, though the render read nothing', () => {
    // The render reads the note (absent); the visitor scrolls before the commit; the hook's layout effect reads it again.
    const read = vi.spyOn(Element.prototype, 'hasAttribute').mockReturnValueOnce(false)
    document.documentElement.setAttribute('data-visitor-input', '')
    try {
      const { result } = inRoute('/', useScrollInput)
      expect(result.current?.current).toBe(true)
    } finally {
      read.mockRestore()
      document.documentElement.removeAttribute('data-visitor-input')
    }
  })
})

describe('useSettledScroll when the visitor scrolled before the sections arrived', () => {
  afterEach(() => {
    document.body.replaceChildren()
    vi.restoreAllMocks()
  })

  function mount(scrolled: boolean) {
    const root = document.createElement('div')
    const target = document.createElement('div')
    target.id = 'demo'
    target.getBoundingClientRect = () => ({ top: 400 }) as DOMRect
    root.append(target)
    document.body.append(root)
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined)
    inRoute('/#demo', () => {
      useSettledScroll({ current: root }, { current: scrolled })
    })
    return scrollTo
  }

  it('applies the address when nothing was scrolled', () => {
    expect(mount(false)).toHaveBeenCalledWith({ top: 400, behavior: 'instant' })
  })

  it('leaves the visitor where they are', () => {
    expect(mount(true)).not.toHaveBeenCalled()
  })
})
