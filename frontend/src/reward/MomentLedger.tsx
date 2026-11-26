import { useState, type ReactNode } from 'react'
import { LedgerContext } from './playback.ts'

/** Remembers, for one page (the round), which earned events have played (playback.ts): each plays once. */
export function MomentLedger({ children }: { children: ReactNode }) {
  const [played] = useState(() => new Set<string>())
  return <LedgerContext value={played}>{children}</LedgerContext>
}
