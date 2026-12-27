import { readFile } from 'node:fs/promises'
import { describe, expect, it } from 'vitest'
import { API_TYPES_PATH, RESPONSE_SCHEMAS_PATH, TEAM_RESPONSE_SCHEMAS_PATH, reduce, renderApiTypes, renderResponseSchemas } from './generate-api-types.ts'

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
    const { site, team } = await renderResponseSchemas()
    expect(await readFile(RESPONSE_SCHEMAS_PATH, 'utf8')).toBe(site)
    expect(await readFile(TEAM_RESPONSE_SCHEMAS_PATH, 'utf8')).toBe(team)
  })

  it('keep team mode in a file of its own, which a build without teams leaves out', async () => {
    const { site, team } = await renderResponseSchemas()
    expect(site).not.toMatch(/team/i)
    expect(team).toContain('"get /v1/team 200"')
    expect(team).toContain('"TeamReport"')
    // Every operation of the file is a team's.
    expect(team.match(/"(get|post) \/[^"]*"/g)?.filter((key) => !key.includes(' /v1/team'))).toEqual([])
  })

  it('cover every success response of every operation', async () => {
    const { site } = await renderResponseSchemas()
    for (const key of [
      'get /v1/demo/scenarios 200',
      'post /v1/demo/scenarios/{scenarioId}/attempts 200',
      'post /v1/scenarios 201',
      'post /v1/scenarios/{scenarioId}/attempts 200',
      'post /v1/scenarios/{scenarioId}/audio 200',
      'get /v1/me/progress 200',
      'post /v1/analyses 200',
      'post /v1/waitlist 202',
    ]) {
      expect(site).toContain(JSON.stringify(key))
    }
  })
})

describe('open enums (x-open-enum)', () => {
  const at = 'Category'
  const known = { type: 'string', enum: ['a', 'b'], pattern: '^[a-z]+$' }

  it('reduce to an enum the run time check leaves open, still bound by the pattern', () => {
    expect(reduce({ ...known, 'x-open-enum': true }, new Set(), at)).toEqual({ open: true, ...known })
    expect(reduce(known, new Set(), at)).toEqual(known)
  })

  it('need a string type, an enum and a pattern, and the value true', () => {
    expect(() => reduce({ type: 'string', enum: ['a'], 'x-open-enum': true }, new Set(), at)).toThrow('needs type string, an enum and a pattern')
    expect(() => reduce({ type: 'integer', enum: [1], pattern: '^1$', 'x-open-enum': true }, new Set(), at)).toThrow('needs type string')
    expect(() => reduce({ ...known, 'x-open-enum': 'yes' }, new Set(), at)).toThrow('must be true')
  })

  it('type as the known values or any other string, and only the open ones', async () => {
    const rendered = await renderApiTypes()
    // Exactly the contract's open enums (backend/tests/contract/test_contract.py, OPEN_ENUMS).
    expect(rendered).toMatch(/IndicatorCategory: \("lookalike_domain" \| [^\n]*\) \| \(string & Record<never, never>\);/)
    expect(rendered).toMatch(/ProblemCode: \("validation_error" \| [^\n]*\) \| \(string & Record<never, never>\);/)
    expect(rendered).toMatch(/QuotaKind: \("model" \| [^\n]*\) \| \(string & Record<never, never>\);/)
    expect(rendered).toMatch(/ModuleStatus: \("not_shown" \| [^\n]*\) \| \(string & Record<never, never>\);/)
    expect(rendered).toContain('Verdict: "phishing" | "legitimate";')
    // IndicatorCategory, the seven progression enums of 1.7.0 and ProblemCode and
    // QuotaKind of 1.8.0, QuotaScope and TeamActivityKind of 1.13.0 (src/api/contract.test.ts).
    expect(rendered.match(/string & Record<never, never>/g)).toHaveLength(12)
  })
})
