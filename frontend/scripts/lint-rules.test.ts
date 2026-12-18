// eslint-plugin-jsx-a11y 6.10.2 declares ESLint up to 9 as its peer, and this
// project runs ESLint 10 (support is pending upstream). An unsupported plugin
// could load and silently report nothing, so this lints known bad JSX through
// the project's own config and requires the strict rules to report it.
import { ESLint } from 'eslint'
import tseslint from 'typescript-eslint'
import { describe, expect, it } from 'vitest'

const FRONTEND = new URL('..', import.meta.url).pathname

async function ruleIds(code: string): Promise<string[]> {
  // The probe is not a file in a TypeScript project, so only typed rules are turned off.
  const eslint = new ESLint({ cwd: FRONTEND, overrideConfig: [{ files: ['**/*.tsx'], ...tseslint.configs.disableTypeChecked }] })
  const [result] = await eslint.lintText(code, { filePath: `${FRONTEND}src/lint-probe.tsx` })
  return (result?.messages ?? []).map((message) => message.ruleId ?? message.message)
}

describe('jsx-a11y under ESLint 10', () => {
  it('reports inaccessible JSX with the strict rules', async () => {
    const ids = await ruleIds(
      'export function Probe() {\n  return (\n    <div onClick={() => undefined}>\n      <img src="x.png" />\n    </div>\n  )\n}\n',
    )
    expect(ids).toEqual(expect.arrayContaining(['jsx-a11y/alt-text', 'jsx-a11y/click-events-have-key-events']))
  })

  it('reports nothing for accessible JSX', async () => {
    expect(await ruleIds('export function Probe() {\n  return <img src="x.png" alt="A fish" />\n}\n')).toEqual([])
  })
})
