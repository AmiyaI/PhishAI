// The badge art's review sheet, served by the dev server only (never part of the build, whose
// one entry is index.html): e2e/screenshots.spec.ts captures it with SCREENSHOTS=1.
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../../styles/index.css'
import { BadgeSheet } from './BadgeSheet.tsx'

const container = document.getElementById('root')
if (!container) throw new Error('The sheet needs its #root element.')
createRoot(container).render(
  <StrictMode>
    <BadgeSheet />
  </StrictMode>,
)
