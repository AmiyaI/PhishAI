/**
 * How the focus sound fades, in seconds: shared by the player (ambient.ts, its own chunk) and by
 * what decides when the audio may sleep (useFocusSound.ts), so the two cannot disagree. Plain
 * numbers: nothing here pulls the synthesiser into the page.
 */

/** Time constant of the fade in: the level reaches 95% in three of them, 1.5 s. */
export const FADE_IN = 0.5
/** Time constant of the fade out: 52 dB down in six of them, 1.5 s. */
export const FADE_OUT = 0.25
/** How long a faded out bed is kept before it is torn down, and the audio then suspended (s). */
export const RETIRE_AFTER = FADE_OUT * 6
