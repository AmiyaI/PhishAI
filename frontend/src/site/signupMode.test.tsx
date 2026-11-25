import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { describe, expect, it } from 'vitest'
import type { SignupMode } from '../config/env.ts'
import { SignupModeProvider, useLiveSignup, useSignupMode } from './signupMode.ts'

function wrapper(build: SignupMode) {
  return ({ children }: { children: ReactNode }) => <SignupModeProvider build={build}>{children}</SignupModeProvider>
}

function live(build: SignupMode) {
  return renderHook(() => ({ mode: useSignupMode(), live: useLiveSignup() }), { wrapper: wrapper(build) })
}

describe('the live sign up mode', () => {
  it('starts as the build’s mode, with nothing learned from the server', () => {
    const { result } = live('waitlist')
    expect(result.current.mode).toBe('waitlist')
    expect(result.current.live).toMatchObject({ mode: 'waitlist', switching: false, closedByServer: false })
  })

  it('follows Cognito refusing sign up: the environment is in waitlist mode now', () => {
    const { result } = live('open')
    act(() => {
      result.current.live.observe('cognito', 'waitlist')
    })
    expect(result.current.mode).toBe('waitlist')
    expect(result.current.live).toMatchObject({ switching: false, closedByServer: true })
  })

  it('follows the API answering signup_open: the environment is open now', () => {
    const { result } = live('waitlist')
    act(() => {
      result.current.live.observe('api', 'open')
    })
    expect(result.current.mode).toBe('open')
    expect(result.current.live.switching).toBe(false)
  })

  it.each([
    ['open', 'cognito', 'waitlist', 'api', 'open'],
    ['waitlist', 'api', 'open', 'cognito', 'waitlist'],
  ] as const)('on a %s build, %s saying %s and then %s saying %s is a switch in progress', (build, first, firstMode, second, secondMode) => {
    const { result } = live(build)
    act(() => {
      result.current.live.observe(first, firstMode)
    })
    act(() => {
      result.current.live.observe(second, secondMode)
    })
    expect(result.current.live.switching).toBe(true)
  })

  it('ends the switch once both answer alike', () => {
    const { result } = live('open')
    act(() => {
      result.current.live.observe('cognito', 'waitlist')
      result.current.live.observe('api', 'open')
    })
    expect(result.current.live.switching).toBe(true)
    act(() => {
      result.current.live.observe('api', 'waitlist')
    })
    expect(result.current.live).toMatchObject({ mode: 'waitlist', switching: false })
  })

  it('agreeing answers change nothing', () => {
    const { result } = live('waitlist')
    act(() => {
      result.current.live.observe('api', 'waitlist')
      result.current.live.observe('cognito', 'waitlist')
    })
    expect(result.current.live).toMatchObject({ mode: 'waitlist', switching: false, closedByServer: true })
  })
})
