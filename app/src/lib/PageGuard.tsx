import { Component, type ReactNode } from 'react'

/** One page going wrong stays on that page: the menu and everything else keep working. Everything saved is in the farm's
 * own file and is untouched. (The phone has the same: mobile/src/ui/Broken.tsx.) */
export class PageGuard extends Component<{ children: ReactNode; quiet?: boolean }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: Error) { return { error } }
  // the map stays behind the other pages: coming back to it tries again, as the words below say
  componentDidUpdate(was: { quiet?: boolean }) { if (was.quiet && !this.props.quiet && this.state.error) this.setState({ error: null }) }
  render() {
    const { error } = this.state
    if (!error) return this.props.children
    if (this.props.quiet) return null
    return (
      <main className="scroll"><div className="page" role="alert">
        <h2>This page could not be shown</h2>
        <p>Nothing you saved is lost. Try again, or open another page and come back.</p>
        <p><button className="solid" onClick={() => this.setState({ error: null })}>Try again</button></p>
        <p className="hint">If it keeps happening, please report it with these words: {error.message}</p>
      </div></main>
    )
  }
}
