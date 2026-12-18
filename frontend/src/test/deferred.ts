/** A promise a test resolves by hand, to hold a mocked response while it checks a loading state. */
export function deferred() {
  let release: () => void = () => {
    throw new Error('deferred() release called before the promise was created.')
  }
  const promise = new Promise<void>((resolve) => {
    release = resolve
  })
  return { promise, release: () => { release() } }
}
