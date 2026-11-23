// Generates src/api/schema.d.ts from the OpenAPI contract at ../api/openapi.yaml.
// A unit test renders the types again and fails when the committed file is stale.
import { writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import openapiTS, { astToString } from 'openapi-typescript'

export const CONTRACT_URL = new URL('../../api/openapi.yaml', import.meta.url)
export const API_TYPES_PATH = fileURLToPath(new URL('../src/api/schema.d.ts', import.meta.url))

const HEADER = `/**
 * Generated from api/openapi.yaml by \`pnpm generate:api\`.
 * Do not edit by hand: change the contract, then regenerate.
 */

`

export async function renderApiTypes(): Promise<string> {
  const ast = await openapiTS(CONTRACT_URL, { silent: true })
  return HEADER + astToString(ast)
}

if (import.meta.main) {
  await writeFile(API_TYPES_PATH, await renderApiTypes(), 'utf8')
  console.log(`Wrote ${API_TYPES_PATH}`)
}
