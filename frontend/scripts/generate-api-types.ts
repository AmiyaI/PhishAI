// Generates, from the OpenAPI contract at ../api/openapi.yaml:
// - src/api/schema.d.ts, the TypeScript types of every path, body and schema;
// - src/api/responseSchemas.ts, the schemas of every success response, which the client
//   checks each response against at run time (src/api/contract.ts);
// - src/api/teamResponseSchemas.ts, the same for team mode's operations (x-feature: team),
//   apart so a build without teams can leave them out.
// A unit test renders both again and fails when a committed file is stale.
import { readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import openapiTS, { astToString, NEVER, STRING, tsIntersection, tsRecord, tsUnion } from 'openapi-typescript'
import type ts from 'typescript'
import { parse } from 'yaml'

export const CONTRACT_URL = new URL('../../api/openapi.yaml', import.meta.url)
export const API_TYPES_PATH = fileURLToPath(new URL('../src/api/schema.d.ts', import.meta.url))
export const RESPONSE_SCHEMAS_PATH = fileURLToPath(new URL('../src/api/responseSchemas.ts', import.meta.url))
export const TEAM_RESPONSE_SCHEMAS_PATH = fileURLToPath(new URL('../src/api/teamResponseSchemas.ts', import.meta.url))

const HEADER = `/**
 * Generated from api/openapi.yaml by \`pnpm generate:api\`.
 * Do not edit by hand: change the contract, then regenerate.
 */

`

/**
 * The contract marks an enum `x-open-enum: true` when a minor version may add values that
 * an older site has to accept (docs/architecture.md, Deploys and versions). Its type is
 * the known values or any other string, so code that reads one must handle a value it does
 * not know (`KnownValues` in src/api/types.ts picks out the known ones).
 */
function openEnum(type: ts.TypeNode, options: { schema?: unknown }): ts.TypeNode | undefined {
  const schema = options.schema
  if (typeof schema !== 'object' || schema === null || !('x-open-enum' in schema) || schema['x-open-enum'] !== true) return undefined
  return tsUnion([type, tsIntersection([STRING, tsRecord(NEVER, NEVER)])])
}

export async function renderApiTypes(): Promise<string> {
  // A property with a `default` stays optional: the contract's defaults are request fields
  // the server fills when absent (startRound's `corrections`, `fixItCheck`), so a client
  // that never sends them, as a site before 1.7.0 never did, type checks as it runs.
  const ast = await openapiTS(CONTRACT_URL, { silent: true, postTransform: openEnum, defaultNonNullable: false })
  return HEADER + astToString(ast)
}

type Json = null | boolean | number | string | Json[] | { [key: string]: Json }
type JsonObject = Record<string, Json>

const isObject = (value: Json | undefined): value is JsonObject => typeof value === 'object' && value !== null && !Array.isArray(value)

/**
 * The keywords the run time check understands (src/api/contract.ts). A keyword outside
 * these, or the dropped ones, stops generation, so the contract can never use a rule the
 * site silently fails to check.
 */
const CHECKED = new Set(['$ref', 'type', 'enum', 'const', 'required', 'properties', 'items', 'minItems', 'maxItems', 'minimum', 'maximum', 'minLength', 'maxLength', 'pattern', 'oneOf', 'discriminator'])
/**
 * Dropped on purpose. Descriptions and formats are documentation. additionalProperties is
 * not enforced by the site: the API may add a field before the site that reads it is live
 * (the deploy applies the API first, docs/architecture.md), and an older page must keep
 * working when it does.
 */
const DROPPED = new Set(['description', 'format', 'additionalProperties'])
/**
 * `x-open-enum: true` becomes `open: true`: the run time check then takes a value outside
 * the enum when it matches the pattern, which an open enum must have, so an unknown value
 * is still a short identifier and never arbitrary text. Only a string enum can be open.
 */
const OPEN_ENUM = 'x-open-enum'
const REF = /^#\/components\/schemas\/(\w+)$/

function refName(ref: Json | undefined): string {
  const name = typeof ref === 'string' ? REF.exec(ref)?.[1] : undefined
  if (!name) throw new Error(`Unsupported $ref ${JSON.stringify(ref)}`)
  return name
}

/** One schema reduced to the checked keywords, with each $ref reduced to the schema's name. */
export function reduce(schema: Json | undefined, refs: Set<string>, at: string): JsonObject {
  if (!isObject(schema)) throw new Error(`${at} is not a schema`)
  const out: JsonObject = {}
  if (Object.hasOwn(schema, OPEN_ENUM)) {
    if (schema[OPEN_ENUM] !== true) throw new Error(`${at}.${OPEN_ENUM} must be true when present`)
    if (schema.type !== 'string' || !Array.isArray(schema.enum) || typeof schema.pattern !== 'string') {
      throw new Error(`${at} is an open enum, so it needs type string, an enum and a pattern`)
    }
    out.open = true
  }
  for (const [key, value] of Object.entries(schema)) {
    if (DROPPED.has(key) || key === OPEN_ENUM) continue
    if (!CHECKED.has(key)) throw new Error(`${at} uses "${key}", which src/api/contract.ts does not check`)
    if (key === '$ref') {
      const name = refName(value)
      refs.add(name)
      out[key] = name
    } else if (key === 'properties') {
      if (!isObject(value)) throw new Error(`${at}.properties is not an object`)
      out[key] = Object.fromEntries(Object.entries(value).map(([name, child]) => [name, reduce(child, refs, `${at}.${name}`)]))
    } else if (key === 'items') {
      out[key] = reduce(value, refs, `${at}[]`)
    } else if (key === 'oneOf') {
      if (!Array.isArray(value)) throw new Error(`${at}.oneOf is not a list`)
      out[key] = value.map((child, index) => reduce(child, refs, `${at}.oneOf[${String(index)}]`))
    } else if (key === 'discriminator') {
      if (!isObject(value) || typeof value.propertyName !== 'string' || !isObject(value.mapping)) {
        throw new Error(`${at}.discriminator needs propertyName and mapping`)
      }
      const mapping = Object.fromEntries(Object.entries(value.mapping).map(([tag, ref]) => [tag, refName(ref)]))
      out[key] = { propertyName: value.propertyName, mapping }
    } else {
      out[key] = value
    }
  }
  return out
}

const SUCCESS = ['200', '201', '202']

/** The schemas a set of responses refers to, and those they refer to, by name. */
function reached(refs: Set<string>, components: JsonObject): JsonObject {
  const schemas: JsonObject = {}
  const pending = [...refs]
  for (let name = pending.shift(); name !== undefined; name = pending.shift()) {
    if (Object.hasOwn(schemas, name)) continue
    const before = new Set(refs)
    schemas[name] = reduce(components[name], refs, name)
    for (const found of refs) if (!before.has(found)) pending.push(found)
  }
  return schemas
}

function schemaFile(responses: JsonObject, schemas: JsonObject): string {
  const sorted = Object.fromEntries(Object.entries(schemas).sort(([a], [b]) => a.localeCompare(b)))
  return `${HEADER}import type { Schema } from './contract.ts'

/** The schema of each success response, by "method path status". */
export const RESPONSES: Readonly<Record<string, Schema>> = ${JSON.stringify(responses, null, 2)}

/** The component schemas those responses refer to, by name. */
export const SCHEMAS: Readonly<Record<string, Schema>> = ${JSON.stringify(sorted, null, 2)}
`
}

/** The two files of response schemas: `site`, and `team` for team mode's operations with the schemas only they reach. */
export async function renderResponseSchemas(): Promise<{ site: string; team: string }> {
  const contract = parse(await readFile(CONTRACT_URL, 'utf8')) as JsonObject
  const paths = contract.paths
  const components = isObject(contract.components) ? contract.components.schemas : undefined
  if (!isObject(paths) || !isObject(components)) throw new Error('The contract has no paths or schemas.')

  const site = { refs: new Set<string>(), responses: {} as JsonObject }
  const team = { refs: new Set<string>(), responses: {} as JsonObject }
  for (const [path, item] of Object.entries(paths)) {
    if (!isObject(item)) continue
    for (const [method, operation] of Object.entries(item)) {
      if (!isObject(operation) || !isObject(operation.responses)) continue
      const { refs, responses } = operation['x-feature'] === 'team' ? team : site
      for (const status of SUCCESS) {
        const response = operation.responses[status]
        if (response === undefined) continue
        const content = isObject(response) ? response.content : undefined
        const body = isObject(content) ? content['application/json'] : undefined
        if (!isObject(body)) throw new Error(`${method} ${path} ${status} has no application/json schema`)
        responses[`${method} ${path} ${status}`] = reduce(body.schema, refs, `${method} ${path} ${status}`)
      }
    }
  }

  const shared = reached(site.refs, components)
  const teams = Object.fromEntries(Object.entries(reached(team.refs, components)).filter(([name]) => !Object.hasOwn(shared, name)))
  return { site: schemaFile(site.responses, shared), team: schemaFile(team.responses, teams) }
}

if (import.meta.main) {
  await writeFile(API_TYPES_PATH, await renderApiTypes(), 'utf8')
  console.log(`Wrote ${API_TYPES_PATH}`)
  const { site, team } = await renderResponseSchemas()
  await writeFile(RESPONSE_SCHEMAS_PATH, site, 'utf8')
  console.log(`Wrote ${RESPONSE_SCHEMAS_PATH}`)
  await writeFile(TEAM_RESPONSE_SCHEMAS_PATH, team, 'utf8')
  console.log(`Wrote ${TEAM_RESPONSE_SCHEMAS_PATH}`)
}
