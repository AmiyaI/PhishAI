// Guards the concrete values in docs/design-rules.md across the source, so a
// stray utility class cannot drift from the design system unnoticed.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'

const SRC = new URL('../src/', import.meta.url).pathname

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return name === 'test' ? [] : sourceFiles(path)
    if (/\.test\.tsx?$/.test(name) || name.endsWith('.d.ts')) return []
    return /\.(tsx?|css)$/.test(name) ? [path] : []
  })
}

const files = sourceFiles(SRC).map((path) => ({ path: relative(SRC, path), text: readFileSync(path, 'utf8') }))
const markup = files.filter((file) => file.path.endsWith('.tsx'))

/** Spacing steps allowed by design rules B2, as Tailwind multipliers of 4px. */
const SPACING = new Set(['0', '0.5', '1', '2', '3', '4', '6', '8', '10', '12', '16', '20', '24'])
const SPACING_CLASS =
  /(?<![\w-])-?(?:p[xytrblse]?|m[xytrblse]?|gap(?:-[xy])?|space-[xy]|inset(?:-[xy])?|top|right|bottom|left|start|end)-(\[[^\]]*\]|[\d.]+)(?![\w.-])/g

function findAll(pattern: RegExp): string[] {
  return markup.flatMap((file) => [...file.text.matchAll(pattern)].map((match) => `${file.path}: ${match[0]}`))
}

describe('design rules', () => {
  it('scans the source', () => {
    expect(markup.length).toBeGreaterThan(10)
  })

  it('uses only the spacing scale (B2)', () => {
    const offenders = markup.flatMap((file) =>
      [...file.text.matchAll(SPACING_CLASS)]
        .filter((match) => !SPACING.has(match[1] ?? ''))
        .map((match) => `${file.path}: ${match[0]}`),
    )
    expect(offenders).toEqual([])
  })

  it('sets text through the named text styles only (B1)', () => {
    expect(findAll(/(?<![\w-])text-(?:xs|sm|base|lg|xl|[2-9]xl|\[[^\]]*\])(?![\w-])/g)).toEqual([])
    expect(findAll(/(?<![\w-])(?:font-(?:thin|extralight|light|normal|medium|semibold|bold|extrabold|black)|leading-\S+)(?![\w-])/g)).toEqual([])
  })

  it('never uses italics or ultra bold weights (B1)', () => {
    expect(findAll(/(?<![\w-])(?:italic|font-black|font-extrabold)(?![\w-])/g)).toEqual([])
    const css = files.filter((file) => file.path.endsWith('.css'))
    for (const file of css) {
      expect(file.text).not.toMatch(/font-style:\s*italic/)
      expect(file.text).not.toMatch(/font-weight:\s*(?:800|900)/)
    }
  })

  it('keeps backgrounds flat (B4)', () => {
    expect(findAll(/(?<![\w-])(?:bg-(?:gradient|linear|radial|conic)\S*|from-\S+|via-\S+|to-\S+)/g)).toEqual([])
    for (const file of files) {
      const gradients = file.text.match(/(?:linear|radial|conic)-gradient\(/g) ?? []
      const allowed = file.path === 'styles/index.css' ? 1 : 0
      expect(gradients.length, `${file.path} gradients`).toBeLessThanOrEqual(allowed)
    }
  })

  it('never borders only one side of a box (B4)', () => {
    expect(findAll(/(?<![\w-])border-[tbrlxyse](?:-\S+)?(?![\w-])/g)).toEqual([])
  })

  it('takes colors from the theme tokens, not literals', () => {
    expect(findAll(/#[0-9a-fA-F]{3,8}\b/g)).toEqual([])
  })

  it('uses Phosphor icons only (B6)', () => {
    // Company logos are not interface icons: they are part of the simulated message, which
    // shows the impersonated company's own design, and come only from Simple Icons, only
    // in the brand folder (src/scenario/brand/logos.ts and the store that loads it).
    const BRAND = /^scenario\/brand\/[^/]+\.ts$/
    const imports = files.flatMap((file) =>
      [...file.text.matchAll(/from '([^']*icon[^']*)'/gi)].map((match) => ({ path: file.path, name: match[1] })),
    )
    const offenders = imports.filter(
      ({ path, name }) => name !== '@phosphor-icons/react' && !(name === 'simple-icons' && BRAND.test(path)),
    )
    expect(offenders).toEqual([])
    expect(imports.some(({ name }) => name === 'simple-icons'), 'the logos are found by this check').toBe(true)
  })

  it('never injects HTML', () => {
    expect(files.filter((file) => file.text.includes('dangerouslySetInnerHTML')).map((file) => file.path)).toEqual([])
    expect(files.filter((file) => /\.innerHTML\s*=/.test(file.text)).map((file) => file.path)).toEqual([])
  })

  it('never animates with a browser default curve (B7)', () => {
    for (const file of files) {
      expect(file.text, file.path).not.toMatch(/(?<![\w-])(?:ease-in-out|ease-in|ease-linear|transition-all)(?![\w-])/)
      expect(file.text, file.path).not.toMatch(/transition:\s*all\b/)
    }
  })
})
