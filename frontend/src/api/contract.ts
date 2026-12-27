// Checks a success response against the contract before anything renders it. The types in
// schema.d.ts only describe what the API should send; at run time the body is whatever
// arrived, and during a deploy or a rollback the API and the site can be different
// versions for a while (docs/architecture.md, Deploys). A body that does not match is
// reported as a ContractError, which every screen shows as its "try again" state, instead
// of reaching a component that reads a field that is not there.
//
// The schemas are generated from api/openapi.yaml (responseSchemas.ts and teamResponseSchemas.ts, by
// scripts/generate-api-types.ts), so they cannot drift from the contract. The generator
// refuses a keyword this file does not check. It drops additionalProperties: a newer API
// may add a field, and an older page must keep working when it does. For the same reason an
// enum the contract marks open (x-open-enum, reduced to `open: true`) takes a value outside
// its list when the value matches the enum's pattern; every other enum is closed.
import { RESPONSES as SITE_RESPONSES, SCHEMAS as SITE_SCHEMAS } from './responseSchemas.ts'
import { RESPONSES as TEAM_RESPONSES, SCHEMAS as TEAM_SCHEMAS } from './teamResponseSchemas.ts'

export type Schema = {
  $ref?: string
  type?: string | readonly string[]
  enum?: readonly unknown[]
  /** An open enum: a value outside `enum` is allowed, still checked against `pattern`. */
  open?: boolean
  const?: unknown
  required?: readonly string[]
  properties?: Readonly<Record<string, Schema>>
  items?: Schema
  minItems?: number
  maxItems?: number
  minimum?: number
  maximum?: number
  minLength?: number
  maxLength?: number
  pattern?: string
  oneOf?: readonly Schema[]
  discriminator?: { propertyName: string; mapping: Readonly<Record<string, string>> }
}

// Team mode's are a file of their own, which a build without it leaves out (vite.config.ts, withoutTeams).
const RESPONSES: Readonly<Record<string, Schema>> = { ...SITE_RESPONSES, ...TEAM_RESPONSES }
const SCHEMAS: Readonly<Record<string, Schema>> = { ...SITE_SCHEMAS, ...TEAM_SCHEMAS }

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function typeOf(value: unknown): string {
  if (value === null) return 'null'
  if (Array.isArray(value)) return 'array'
  if (typeof value === 'number') return Number.isInteger(value) ? 'integer' : 'number'
  return typeof value
}

function hasType(value: unknown, type: string): boolean {
  const actual = typeOf(value)
  return actual === type || (type === 'number' && actual === 'integer')
}

/** A string's length as JSON Schema counts it: in code points, not UTF-16 units. */
function codePoints(value: string): number {
  return value.match(/[\s\S]/gu)?.length ?? 0
}

const patterns = new Map<string, RegExp>()
function pattern(source: string): RegExp {
  let compiled = patterns.get(source)
  if (!compiled) {
    compiled = new RegExp(source, 'u')
    patterns.set(source, compiled)
  }
  return compiled
}

function named(name: string): Schema {
  const schema = Object.hasOwn(SCHEMAS, name) ? SCHEMAS[name] : undefined
  if (!schema) throw new Error(`The generated contract has no schema ${name}.`)
  return schema
}

/** Where the value breaks the schema, as a JSON path and a reason, or null when it matches. */
export function violation(schema: Schema, value: unknown, at = '$'): string | null {
  if (schema.$ref !== undefined) return violation(named(schema.$ref), value, at)

  if (schema.type !== undefined) {
    const types = typeof schema.type === 'string' ? [schema.type] : schema.type
    if (!types.some((type) => hasType(value, type))) return `${at} is ${typeOf(value)}, not ${types.join(' or ')}`
  }
  if (schema.const !== undefined && value !== schema.const) return `${at} is not ${JSON.stringify(schema.const)}`
  if (schema.enum !== undefined && schema.open !== true && !schema.enum.includes(value)) return `${at} is not one of ${schema.enum.join(', ')}`

  if (typeof value === 'string') {
    const length = codePoints(value)
    if (schema.minLength !== undefined && length < schema.minLength) return `${at} is shorter than ${String(schema.minLength)}`
    if (schema.maxLength !== undefined && length > schema.maxLength) return `${at} is longer than ${String(schema.maxLength)}`
    if (schema.pattern !== undefined && !pattern(schema.pattern).test(value)) return `${at} does not match ${schema.pattern}`
  }
  if (typeof value === 'number') {
    if (schema.minimum !== undefined && value < schema.minimum) return `${at} is below ${String(schema.minimum)}`
    if (schema.maximum !== undefined && value > schema.maximum) return `${at} is above ${String(schema.maximum)}`
  }
  if (Array.isArray(value)) {
    if (schema.minItems !== undefined && value.length < schema.minItems) return `${at} has fewer than ${String(schema.minItems)} items`
    if (schema.maxItems !== undefined && value.length > schema.maxItems) return `${at} has more than ${String(schema.maxItems)} items`
    if (schema.items !== undefined) {
      for (const [index, item] of value.entries()) {
        const found = violation(schema.items, item, `${at}[${String(index)}]`)
        if (found) return found
      }
    }
  }
  if (isRecord(value)) {
    for (const name of schema.required ?? []) if (!Object.hasOwn(value, name)) return `${at}.${name} is missing`
    for (const [name, child] of Object.entries(schema.properties ?? {})) {
      if (!Object.hasOwn(value, name)) continue
      const found = violation(child, value[name], `${at}.${name}`)
      if (found) return found
    }
  }

  if (schema.oneOf !== undefined) {
    if (schema.discriminator !== undefined) {
      // The contract names the variant: check against that one only, for a precise reason.
      const { propertyName, mapping } = schema.discriminator
      const tag = isRecord(value) ? value[propertyName] : undefined
      const target = typeof tag === 'string' && Object.hasOwn(mapping, tag) ? mapping[tag] : undefined
      if (target === undefined) return `${at}.${propertyName} is not one of ${Object.keys(mapping).join(', ')}`
      return violation(named(target), value, at)
    }
    const matches = schema.oneOf.filter((option) => violation(option, value, at) === null).length
    if (matches !== 1) return `${at} matches ${String(matches)} of the allowed shapes, not exactly one`
  }
  return null
}

/** Where the body of this success response breaks the contract, or null when it matches. */
export function responseViolation(method: string, path: string, status: number, body: unknown): string | null {
  const key = `${method} ${path} ${String(status)}`
  const schema = Object.hasOwn(RESPONSES, key) ? RESPONSES[key] : undefined
  if (!schema) return `the contract defines no ${key} response`
  return violation(schema, body)
}
