// @vitest-environment node
import { readFile } from 'node:fs/promises'
import { describe, expect, it } from 'vitest'
import { API_TYPES_PATH, renderApiTypes } from './generate-api-types.ts'

describe('generated API types', () => {
  it('match api/openapi.yaml (run `pnpm generate:api` if this fails)', async () => {
    const committed = await readFile(API_TYPES_PATH, 'utf8')
    expect(committed).toBe(await renderApiTypes())
  })

  it('start with a header that names the source and the command', async () => {
    const rendered = await renderApiTypes()
    expect(rendered.startsWith('/**\n * Generated from api/openapi.yaml by `pnpm generate:api`.')).toBe(true)
  })
})
