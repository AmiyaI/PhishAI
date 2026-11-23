import { describe, expect, it } from 'vitest'
import { readAuthRouteState } from './routeState.ts'

describe('readAuthRouteState', () => {
  it('keeps a return path on this site, with its query and hash', () => {
    expect(readAuthRouteState({ from: '/app/progress?tab=email#recent' }).from).toBe('/app/progress?tab=email#recent')
  })

  it.each(['//evil.example/', '/\\evil.example', '/\\/evil.example', '\\\\evil.example', 'https://evil.example/app', 'app/train', ''])(
    'drops a return address that is not a path on this site: %s',
    (from) => {
      expect(readAuthRouteState({ from }).from).toBeUndefined()
    },
  )

  it('reads the other fields and ignores wrong types', () => {
    expect(readAuthRouteState({ expired: true, notice: 'Done.', email: 'a@example.com' })).toEqual({
      expired: true,
      notice: 'Done.',
      email: 'a@example.com',
    })
    expect(readAuthRouteState({ from: 3, expired: 'yes' })).toEqual({})
    expect(readAuthRouteState(null)).toEqual({})
  })
})
