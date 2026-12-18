// eslint-plugin-jsx-a11y ships no type declarations. This declares the part of
// its public API that eslint.config.ts uses.
declare module 'eslint-plugin-jsx-a11y' {
  import type { Linter } from 'eslint'

  const plugin: {
    flatConfigs: {
      recommended: Linter.Config
      strict: Linter.Config
    }
  }
  export default plugin
}
