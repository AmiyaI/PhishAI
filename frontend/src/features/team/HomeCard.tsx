import { lazy, Suspense } from 'react'

const DueCard = lazy(async () => ({ default: (await import('./DueCard.tsx')).DueCard }))

/** Home's part of team mode, downloaded with Home and never with the landing page. Nothing holds its place: most people have nothing due. */
export function HomeCard() {
  return (
    <Suspense fallback={null}>
      <DueCard />
    </Suspense>
  )
}
