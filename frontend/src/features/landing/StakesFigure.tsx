import type { CSSProperties } from 'react'
import { figureGlyphs, glyphStep } from './stakeBeats.ts'

/**
 * A sourced figure, large. It arrives by fading in whole while its
 * characters rise into place one after another (sections.css, .stakes-glyph),
 * so it reads as its one true value at every moment: nothing counts, and no
 * part of it is ever legible without the rest. The arrival is a CSS animation, so it follows the section's motion
 * state and is gone under the footer pause and reduced motion. A screen
 * reader reads the figure once, whole.
 */
export function StakesFigure({ figure, className }: { figure: string; className: string }) {
  const glyphs = figureGlyphs(figure)
  const style = { '--glyph-step': `${String(glyphStep(glyphs.count))}ms` } as CSSProperties
  return (
    <p className={`stakes-figure ${className}`}>
      <span aria-hidden className="stakes-glyphs" style={style}>
        {glyphs.words.map((word, position) => (
          <span key={word.key}>
            {position > 0 ? ' ' : null}
            <span className="stakes-word">
              {word.chars.map((glyph) => (
                <span key={glyph.index} className="stakes-glyph" style={{ '--i': glyph.index } as CSSProperties}>
                  {glyph.char}
                </span>
              ))}
            </span>
          </span>
        ))}
      </span>
      <span className="sr-only">{figure}</span>
    </p>
  )
}
