import { Component, type ErrorInfo, type ReactNode } from 'react'
import { CrashPage } from './CrashPage.tsx'

type State = { failed: boolean }

/**
 * The last line: an error outside every route (the providers around the router) shows the
 * same branded page instead of a blank one. Errors in routes are caught nearer, by their
 * error elements (routes.tsx), so the site's header and footer stay.
 */
export class AppErrorBoundary extends Component<{ children: ReactNode }, State> {
  override state: State = { failed: false }

  static getDerivedStateFromError(): State {
    return { failed: true }
  }

  override componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error(error, info.componentStack)
  }

  override render() {
    return this.state.failed ? <CrashPage standalone /> : this.props.children
  }
}
