/**
 * A small wrapper over navigator.vibrate. Where it works (caniuse, October 2026): Chromium
 * browsers on Android phones (Chrome, Edge, Samsung Internet). Not on iPhone or iPad, not in
 * Safari, and not in Firefox (it dropped the API in version 129). Desktop Chrome has the
 * function but no motor, so a device without a touch screen is not offered it either.
 *
 * Never without a gesture: Chrome ignores a call before the page was pressed, and so does this,
 * explicitly. The phone's own settings (Do Not Disturb, vibration off) still win.
 */

/** The devices the setting is offered on: the API is there, and the main pointer is a finger. */
export function vibrationSupported(): boolean {
  const vibrate = (navigator as Partial<Navigator>).vibrate
  return typeof vibrate === 'function' && typeof window.matchMedia === 'function' && window.matchMedia('(pointer: coarse)').matches
}

/** The page has been pressed at least once (unknown where the browser does not say: the browser's own rule then applies). */
function pressedOnce(): boolean {
  const activation = (navigator as Partial<Navigator>).userActivation
  return activation === undefined || activation.hasBeenActive
}

/** Vibrates a pattern (on, off, on... in ms). False when the device cannot, or nothing was pressed yet. */
export function vibrate(pattern: readonly number[]): boolean {
  if (!vibrationSupported() || !pressedOnce()) return false
  try {
    return navigator.vibrate([...pattern])
  } catch {
    return false
  }
}

/** Stops a vibration under way (a skipped moment). */
export function stopVibration(): void {
  if (!vibrationSupported() || !pressedOnce()) return
  try {
    navigator.vibrate(0)
  } catch {
    // Nothing to stop.
  }
}
