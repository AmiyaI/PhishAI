// TypeScript 7 (the native compiler) ships no classic JavaScript API, but
// typescript-eslint and openapi-typescript import "typescript" as a library and
// need the TypeScript 6 API. Microsoft publishes that API as
// @typescript/typescript6. This hook gives exactly those packages a private
// dependency on it under the name they import, so `tsc` and every other
// consumer in the project keep resolving TypeScript 7.
'use strict'

const TYPESCRIPT_6_API = 'npm:@typescript/typescript6@6.0.2'

const NEEDS_TYPESCRIPT_6_API = new Set([
  '@typescript-eslint/eslint-plugin',
  '@typescript-eslint/parser',
  '@typescript-eslint/project-service',
  '@typescript-eslint/tsconfig-utils',
  '@typescript-eslint/type-utils',
  '@typescript-eslint/typescript-estree',
  '@typescript-eslint/utils',
  'openapi-typescript',
  'ts-api-utils',
  'typescript-eslint',
])

function readPackage(pkg) {
  if (!NEEDS_TYPESCRIPT_6_API.has(pkg.name)) return pkg
  if (pkg.peerDependencies) delete pkg.peerDependencies.typescript
  if (pkg.peerDependenciesMeta) delete pkg.peerDependenciesMeta.typescript
  pkg.dependencies = { ...pkg.dependencies, typescript: TYPESCRIPT_6_API }
  return pkg
}

module.exports = { hooks: { readPackage } }
