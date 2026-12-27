// The Unicode form of a host label the browser hands back as "xn--…", so that the page can
// show the letters a person would see. Decoding only (RFC 3492, section 6.2): the browser's
// own URL parser does the encoding and refuses labels that do not decode.
const BASE = 36
const T_MIN = 1
const T_MAX = 26
const SKEW = 38
const DAMP = 700

function adapt(delta: number, points: number, first: boolean): number {
  let scaled = first ? Math.floor(delta / DAMP) : delta >> 1
  scaled += Math.floor(scaled / points)
  let bias = 0
  while (scaled > ((BASE - T_MIN) * T_MAX) >> 1) {
    scaled = Math.floor(scaled / (BASE - T_MIN))
    bias += BASE
  }
  return bias + Math.floor(((BASE - T_MIN + 1) * scaled) / (scaled + SKEW))
}

function digit(code: number): number {
  if (code >= 0x30 && code <= 0x39) return code - 0x30 + 26
  if (code >= 0x61 && code <= 0x7a) return code - 0x61
  return BASE
}

function decode(input: string): string | null {
  const split = input.lastIndexOf('-')
  const output = Array.from(input.slice(0, Math.max(split, 0)), (character) => character.charCodeAt(0))
  let [code, index, bias] = [128, 0, 72]
  for (let at = split > 0 ? split + 1 : 0; at < input.length; ) {
    const before = index
    let weight = 1
    for (let step = BASE; ; step += BASE) {
      const value = at < input.length ? digit(input.charCodeAt(at)) : BASE
      at += 1
      if (value >= BASE) return null
      index += value * weight
      const threshold = Math.min(Math.max(step - bias, T_MIN), T_MAX)
      if (value < threshold) break
      weight *= BASE - threshold
    }
    const length = output.length + 1
    bias = adapt(index - before, length, before === 0)
    code += Math.floor(index / length)
    index %= length
    if (code > 0x10ffff) return null
    output.splice(index, 0, code)
    index += 1
  }
  return String.fromCodePoint(...output)
}

/** The host as a person sees it. A label that does not decode stays as it is. */
export function unicodeHost(host: string): string {
  return host
    .split('.')
    .map((label) => (label.startsWith('xn--') ? (decode(label.slice(4)) ?? label) : label))
    .join('.')
}
