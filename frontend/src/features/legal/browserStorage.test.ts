// The privacy page's "Cookies and browser storage" section says what the sound settings keep on the device.
// This holds it to what the code stores: every kind of entry the sound store writes is named there, and
// what survives a sign out is exactly what the section says.
import { describe, expect, it } from 'vitest'
import { focusKeys } from '../../focus/storage.ts'
import { HELD_OFF_SUFFIX, PROBE_KEY, SOUND_ENTRY_SUFFIXES, keepSoundSettingsOf, migrateLegacyChoices, readStoredSetting, soundKeys, storeSetting } from '../../reward/sound/soundStore.ts'
import { privacy } from './content.ts'

const section = privacy.sections.find((candidate) => candidate.heading === 'Cookies and browser storage')
const text = (section?.paragraphs ?? []).map((paragraph) => (typeof paragraph === 'string' ? paragraph : paragraph.map((part) => (typeof part === 'string' ? part : part.text)).join(''))).join(' ')

const OWNER = 'sub-privacy'
const { sound } = soundKeys(OWNER)
const ambient = `phishai-sound:${OWNER}:focus-ambient`

describe('the privacy page and the sound settings’ storage', () => {
  it('says a saved mute survives signing out, and a mute that could not be saved does not', () => {
    expect(text).toMatch(/except a mute you saved/)
    expect(text).toMatch(/If a setting you turned off could not be saved/)
    expect(text).toMatch(/removed when you sign out/)
  })

  it('names the account id the entries are kept under, the note that the choices were set up, and the tab only record', () => {
    expect(text).toMatch(/kept under your account’s id/)
    expect(text).toMatch(/signed out device still holds that id beside a saved mute/)
    expect(text).toMatch(/note that your choices were set up/)
    expect(text).toMatch(/this tab’s session storage/)
  })

  it('matches what is stored: after a sign out only the saved mutes, the marker and nothing in the tab remain', () => {
    migrateLegacyChoices(OWNER)
    storeSetting(sound, false)
    storeSetting(ambient, true)
    expect(Object.keys(window.localStorage).sort()).toEqual([ambient, `phishai-sound:${OWNER}:migrated`, sound].sort())
    // A mute that could not be saved is only in this tab's session storage.
    window.sessionStorage.setItem(`${ambient}:held-off`, '1')
    expect(readStoredSetting(ambient, true)).toBe(false)
    keepSoundSettingsOf(null)
    expect(Object.keys(window.localStorage).sort()).toEqual([`phishai-sound:${OWNER}:migrated`, sound].sort())
    expect(Object.keys(window.sessionStorage)).toEqual([])
  })

  it('names every kind of entry the code can write under the sound prefix, or lists it as an exception here', () => {
    const owner = 'sub-kinds'
    const prefix = `phishai-sound:${owner}:`
    const focus = focusKeys(owner)
    const written = [
      ...SOUND_ENTRY_SUFFIXES,
      ...[focus.timer, focus.ambient, focus.kind, focus.volume, ...Object.values(focus.length)].map((key) => key.slice(prefix.length)),
      // A setting's tab only record is its own key with a suffix.
      HELD_OFF_SUFFIX,
    ]
    /** What the privacy text says of each kind: a suffix with no line here fails, so a new kind of entry cannot go unsaid. */
    const said: readonly [RegExp, RegExp][] = [
      [/^(sound|vibration)$/, /sound and vibration choices/],
      [/^migrated$/, /note that your choices were set up/],
      [/^focus-(ambient|kind|volume|length-.+)$/, /focus timer preferences/],
      [/^focus-timer$/, /focus timer of that tab/],
      [new RegExp(`^${HELD_OFF_SUFFIX}$`), /session storage holds a record/],
    ]
    const unsaid = written.filter((suffix) => !said.some(([kind, phrase]) => kind.test(suffix) && phrase.test(text)))
    expect(unsaid).toEqual([])
    // The one exception: the probe key is written and removed at once, so nothing of it is ever kept.
    expect(PROBE_KEY.startsWith('phishai-sound:device:')).toBe(true)
  })
})
