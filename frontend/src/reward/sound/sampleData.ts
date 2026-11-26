/**
 * The reward sounds' recordings (samples/*.mp3, CC0, samples/README.md), as base64 data: URLs
 * inside this module, so they arrive as one script chunk from the site itself (script-src 'self'),
 * fingerprinted and cached like the rest of the build. Only engine.ts imports it, and only when
 * it is made (sound on, after a press): the site's first load and the engine's own chunk never
 * carry it. bank.ts says what each file is; scripts/reward-sounds.test.ts holds the two to each other and the files to their budget.
 */
/// <reference types="vite/client" />
const files = import.meta.glob<string>('./samples/*.mp3', { query: '?inline', import: 'default', eager: true })

export const SAMPLE_DATA: Readonly<Record<string, string>> = Object.freeze(
  Object.fromEntries(Object.entries(files).map(([path, url]) => [path.replace(/^\.\/samples\/(.+)\.mp3$/, '$1'), url])),
)
