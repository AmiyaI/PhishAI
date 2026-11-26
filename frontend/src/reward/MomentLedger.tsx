import { useState, type ReactNode } from 'react'
import { LedgerContext, playedEvents } from './playback.ts'

/** Remembers, for one page (the round), which earned events have played (playback.ts): each plays once. */
export function MomentLedger({ children }: { children: ReactNode }) {
  const [played] = useState(playedEvents)
  return <LedgerContext value={played}>{children}</LedgerContext>
}
