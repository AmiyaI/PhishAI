import { readFile } from 'node:fs/promises'
import { describe, expect, it } from 'vitest'
import { API_TYPES_PATH, RESPONSE_SCHEMAS_PATH, renderApiTypes, renderResponseSchemas } from './generate-api-types.ts'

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

describe('generated response schemas', () => {
  it('match api/openapi.yaml (run `pnpm generate:api` if this fails)', async () => {
    const committed = await readFile(RESPONSE_SCHEMAS_PATH, 'utf8')
    expect(committed).toBe(await renderResponseSchemas())
  })

  it('cover every success response of every operation', async () => {
    const rendered = await renderResponseSchemas()
    for (const key of [
      'get /v1/demo/scenarios 200',
      'post /v1/demo/scenarios/{scenarioId}/attempts 200',
      'post /v1/scenarios 201',
      'post /v1/scenarios/{scenarioId}/attempts 200',
      'post /v1/scenarios/{scenarioId}/audio 200',
      'get /v1/me/progress 200',
      'post /v1/analyses 200',
    ]) {
      expect(rendered).toContain(JSON.stringify(key))
    }
  })
})
