import prismFish from '../../features/landing/art/prism-fish-860.webp'
import { BadgeArt } from '../../progression/badges/BadgeArt.tsx'

/** One achievement per group, the four shapes. */
const SHAPES = ['first_catch', 'domain_eye', 'reporter', 'week'] as const

/**
 * The large badges beside the landing page's glass fish, the family they belong to: the four
 * shapes at 128 px (the detail window and the earned moment draw them there, with their depth) on
 * the two surfaces they sit on, the smaller sizes beside them, and the fish on the page. Inline
 * styles: the dev server serves the sheet, never the build.
 */
export function FishStudy() {
  return (
    <section className="flex flex-wrap items-center gap-8" aria-label="Beside the fish" data-study="fish">
      {(['bg-surface', 'bg-surface-2'] as const).map((surface) => (
        <div key={surface} className={`grid grid-cols-2 gap-6 rounded-3xl p-6 ${surface}`} style={{ gridTemplateColumns: 'repeat(2, 128px)' }}>
          {SHAPES.map((id) => (
            <BadgeArt key={id} id={id} state="earned" size={128} />
          ))}
        </div>
      ))}
      <img src={prismFish} alt="" width={400} height={305} />
      <div className="flex flex-col items-center gap-6 rounded-3xl bg-surface p-6">
        <div className="flex items-end gap-4">
          {SHAPES.map((id) => (
            <BadgeArt key={id} id={id} state="earned" size={64} />
          ))}
        </div>
        <div className="flex items-end gap-4">
          {SHAPES.map((id) => (
            <BadgeArt key={id} id={id} state="earned" size={40} />
          ))}
          {SHAPES.map((id) => (
            <BadgeArt key={id} id={id} state="earned" size={24} />
          ))}
        </div>
      </div>
    </section>
  )
}
