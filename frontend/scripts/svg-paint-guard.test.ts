// The guard that the badge drawing holds no colour of its own (svg-paint-guard.ts), proved on
// every way a colour could be written, and on the real drawing mutated as Codex did (#38).
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { literalPaintViolations } from './svg-paint-guard.ts'

const ART = readFileSync(new URL('../src/progression/badges/BadgeArt.tsx', import.meta.url), 'utf8')

/** A component drawing `body` inside an SVG, with the helpers BadgeArt uses beside it. */
const drawn = (body: string, before = '') => `
const PAINT = 'red'
const TABLE = { a: 'red', b: 'none' }
const ok = (name: string) => \`url(#u-\${name})\`
function colour() { return '#ff0000' }
${before}
export function Art({ uid, on }: { uid: string; on: boolean }) {
  const ref = (name: string) => \`url(#\${uid}-\${name})\`
  return <svg>${body}</svg>
}
`

describe('the badge drawing’s own colours', () => {
  it('finds none in the real drawing', () => {
    expect(literalPaintViolations(ART, 'BadgeArt.tsx')).toEqual([])
  })

  it('catches Codex’s mutation: the volume core painted {\'red\'} (Codex’s review of #38)', () => {
    const mutated = ART.replace("fill={ref('vcore')}", "fill={'red'}")
    expect(mutated).not.toBe(ART)
    expect(literalPaintViolations(mutated, 'BadgeArt.tsx')).toHaveLength(1)
  })

  it.each([
    ['a double quoted attribute', '<path fill="red" />'],
    ['a single quoted attribute', "<path fill='red' />"],
    ['an expression', "<path fill={'red'} />"],
    ['a template', '<path stroke={`#ff0000`} />'],
    ['a template around a colour', '<path stroke={`rgb(${String(255)} 0 0)`} />'],
    ['a url with a colour fallback', '<path fill={`url(#${uid}-x) red`} />'],
    ['a conditional', "<path fill={on ? ref('x') : 'red'} />"],
    ['a fallback', "<path fill={undefined ?? 'red'} />"],
    ['an or', "<path fill={'' || 'red'} />"],
    ['a constant', '<path fill={PAINT} />'],
    ['a constant table', '<path fill={TABLE.a} />'],
    ['a constant table read by key', "<path fill={TABLE['a']} />"],
    ['a helper that returns a colour', '<path fill={colour()} />'],
    ['a colour from another module (it cannot be read here)', '<path fill={imported} />'],
    ['an unknown call', '<path fill={other()} />'],
    ['a spread object', "<path {...{ fill: 'red' }} />"],
    ['a spread constant', '<path {...SPREAD} />', "const SPREAD = { stroke: 'red' }"],
    ['a spread helper', '<path {...paints()} />', "function paints() { return { stroke: 'red' } }"],
    ['a conditional spread', "<path {...(on ? { fill: 'red' } : {})} />"],
    ['an unreadable spread', '<path {...props} />'],
    ['a style object', "<path style={{ fill: 'red' }} />"],
    ['a style object’s stop colour', "<stop style={{ stopColor: '#fff' }} />"],
    ['a stop colour', '<stop stopColor="white" />'],
    ['a stop colour in kebab case', '<stop stop-color="white" />'],
    ['a flood colour', "<feFlood floodColor={'black'} />"],
    ['a lighting colour', '<feDiffuseLighting lightingColor="white" />'],
    ['a component’s colour prop', '<Icon color="red" />'],
    ['a paint passed to a component', '<Arc stroke="red" />'],
    ['a shorthand paint', '<path {...{ fill }} />', "const fill = 'red'"],
    ['a colour as a component’s destructured default', '<Arc />', "function Arc({ stroke = 'red' }: { stroke?: string }) { return <path stroke={stroke} /> }"],
    ['a colour as a renamed destructured default', '<Arc />', "function Arc({ stroke: line = 'red' }: { stroke?: string }) { return <path stroke={line} /> }"],
    ['a colour in a table reached through a spread', '<path fill={SPREAD_TABLE.fill} />', "const BASE = { fill: 'red' }\nconst SPREAD_TABLE = { ...BASE, d: 'M0 0' }"],
    ['a colour in an array table reached through a spread', '<path fill={LIST[0]} />', "const BASE = ['red']\nconst LIST = [...BASE]"],
    ['a colour in a spread of something unreadable', '<path fill={UNKNOWN_TABLE.fill} />', 'const UNKNOWN_TABLE = { ...imported }'],
    ['a colour in a nested table', '<path fill={NESTED.a.fill} />', "const NESTED = { a: { fill: 'red' } }"],
    ['a colour in a table spread into the element', '<path {...PAINTS.warm} />', "const PAINTS = { warm: { fill: 'red' } }"],
    ['a colour in a table spread by an unknown key', '<path {...PAINTS[key]} />', "const key = 'warm' as string\nconst PAINTS = { warm: { fill: 'red' } }"],
    ['a style passed through a shorthand spread', '<path {...{ style }} />', "const style = { fill: 'red' }"],
    ['a style passed through a shorthand spread, inline', "<path {...{ style: { fill: 'red' } }} />"],
    ['a computed literal key', "<path {...{ ['fill']: 'red' }} />"],
    ['a computed literal key in a table', "<path fill={TABLE2.fill} />", "const TABLE2 = { ['fill']: 'red' }"],
    ['a computed key it cannot read', "<path {...{ [name]: 'red' }} />", "const name = 'fill' as string"],
    ['a table value read by a key it cannot read', '<path fill={TABLE3[key]} />', "const key = 'a' as string\nconst TABLE3 = { a: 'none', b: 'red' }"],
    ['a method beside the key being read (a table holds only literals)', '<path fill={M.fill} />', "const M = { fill: 'none', d() { return 'M0 0' } } as const"],
    ['an accessor beside the key being read', '<path fill={M2.fill} />', "const M2 = { fill: 'var(--tone)', get other() { return 1 } } as const"],
    ['a table that spreads another', '<path fill={P.fill} />', "const BASE = { fill: 'none' } as const\nconst P = { ...BASE, d: 'M0 0' } as const"],
    ['an array table', '<path fill={LIST[1]} />', "const LIST = ['M0 0', 'none'] as const"],
    ['a nested table', '<path fill={N.a.fill} />', "const N = { a: { fill: 'none' } } as const"],
    ['a table not declared as const', '<path fill={P0.fill} />', "const P0 = { fill: 'none' }"],
    ['a table spread into the element', '<path {...T.warm} />', "const T = { warm: { fill: 'none' } } as const"],
    ['a style passed through a shorthand spread', '<path {...{ style }} />', 'const style = { width: 4 }'],
    ['a default on the whole parameter', '<Arc />', "function Arc({ fill } = { fill: 'red' }) { return <path fill={fill} /> }"],
    ['a helper’s argument that becomes the paint', "<path fill={pick('red')} />", 'const pick = (c: string) => c'],
    ['a table written to after it was declared', '<path fill={W.fill} />', "const W = { fill: 'none' } as const\n;(W as any).fill = 'red'"],
    ['a table written through an alias', '<path fill={W2.fill} />', "const W2 = { fill: 'none' } as const\nconst alias = W2\n;(alias as any).fill = 'red'"],
    ['a table whose key is written', '<path fill={W3.fill} />', "const W3 = { fill: 'none' } as const\nW3['fill'] = 'red'"],
    ['a __proto__ value', "<path {...{ __proto__: { fill: 'red' } }} />"],
    ['a __proto__ key in a table', '<path fill={W4.fill} />', "const W4 = { __proto__: { fill: 'red' }, fill: 'none' } as const"],
    ['one object used as a style and as props', '<path style={SHARED} {...SHARED} />', "const SHARED = { fill: 'red' }"],
    ['an interpolated reference that carries a fallback', '<path fill={`url(#${uid}) red`} />'],
    ['an interpolated call in a reference', '<path fill={`url(#${id()}-x)`} />', 'const id = () => "a) red"'],
    ['a cast through unknown', "<path fill={'red' as unknown as string} />"],
    ['a method in a table', '<path fill={TABLE4.fill} />', "const TABLE4 = { fill() { return 'red' } }"],
    ['a token with a colour fallback', '<path fill="var(--tone, red)" />'],
    ['a token with a hex fallback in an expression', "<path fill={'var(--tone, #fff)'} />"],
    ['a token with a fallback that is another token then a colour', '<path stroke="var(--a, var(--b, blue))" />'],
    ['a token followed by a colour', '<path fill="var(--tone) red" />'],
    ['a keyword with a colour after it', '<path fill="inherit red" />'],
    ['a frozen table holding a colour', '<path fill={FROZEN.fill} />', "const FROZEN = Object.freeze({ fill: 'red' })"],
    ['a method under the key being read, in a frozen table', '<path fill={FROZEN2.fill} />', "const FROZEN2 = Object.freeze({ fill() { return 'red' }, d: 'M0 0' })"],
    ['an accessor under the key being read', '<path fill={ACC.fill} />', "const ACC = { get fill() { return 'red' } }"],
  ])('catches %s', (_, body, before = '') => {
    expect(literalPaintViolations(drawn(body, before))).not.toEqual([])
  })

  it.each([
    ['none, quoted any way', `<path fill="none" /><path fill='none' /><path fill={'none'} /><path fill = "none" />`],
    ['an attribute over several lines', `<path\n  d="M0 0"\n  fill={\n    ref('body')\n  }\n/>`],
    ['the inherited colour', '<path fill="currentColor" />'],
    ['a reference built in place', '<path stroke={`url(#${uid}-arc)`} />'],
    ['a reference helper', "<path fill={ref('body')} /><path fill={ok('x')} />"],
    ['a conditional reference', "<path stroke={on ? ref('rim') : undefined} />"],
    ['a spread with no paint', "<path {...{ pathLength: 100, strokeDasharray: '64 9' }} />"],
    ['a conditional spread with no paint', "<path {...(on ? { pathLength: 100 } : {})} />"],
    ['a component’s own paint prop, checked where it is drawn', '<Arc stroke={ref("arc")} />', 'function Arc({ stroke }: { stroke: string }) { return <path stroke={stroke} /> }'],
    ['a theme token with no fallback', '<path fill="var(--tone)" /><path stroke={`var(--rim-1)`} />'],
    ['the inherited colour in any case', '<path fill="currentcolor" /><path stroke="CurrentColor" />'],
    ['transparent', '<path fill="transparent" />'],
    ['the CSS-wide keywords', '<path fill="inherit" /><path fill="initial" /><path fill="unset" /><path fill="revert" /><path fill="revert-layer" />'],
    ['the context paints', '<path fill="context-fill" /><path stroke="context-stroke" />'],
    ['a frozen table of references', '<path fill={FROZEN.fill} d={FROZEN.d} />', "const FROZEN = Object.freeze({ fill: 'none', d: 'M0 0' })"],
    ['a style without paint', '<span style={{ width: 4, height: 4 }} />'],
    ['a paint read from a table whose other values are not paints', "<path fill={P.fill} d={P.d} />", "const P = { fill: 'none', d: 'M0 0' } as const"],
    ['a paint read by a literal key from such a table', "<path fill={P['fill']} />", "const P = { fill: 'none', d: 'M0 0' } as const"],
    ['a paint in a spread object beside a path', "<path {...{ fill: 'none', d: 'M0 0' }} />"],
    ['a computed literal key that is a reference', "<path {...{ ['fill']: 'none', ['d']: 'M0 0' }} />"],
    ['a computed literal key in a table', '<path fill={P.fill} />', "const P = { ['fill']: 'none', d: 'M0 0' } as const"],
    ['a component’s destructured default that is a reference', '<Arc />', "function Arc({ stroke = 'none' }: { stroke?: string }) { return <path stroke={stroke} /> }"],
  ])('passes %s', (_, body, before = '') => {
    expect(literalPaintViolations(drawn(body, before))).toEqual([])
  })
})
