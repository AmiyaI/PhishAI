import { Link } from 'react-router'
import { Canonical } from '../../site/Canonical.tsx'
import type { LegalDocument, Paragraph } from './content.ts'

function paragraphKey(paragraph: Paragraph): string {
  return typeof paragraph === 'string' ? paragraph : paragraph.map((part) => (typeof part === 'string' ? part : part.text)).join('')
}

function Text({ paragraph }: { paragraph: Paragraph }) {
  if (typeof paragraph === 'string') return paragraph
  return paragraph.map((part, index) =>
    typeof part === 'string' ? (
      part
    ) : (
      <a key={index} href={part.href} className="text-link" rel="noreferrer">
        {part.text}
      </a>
    ),
  )
}

export function LegalPage({ document }: { document: LegalDocument }) {
  return (
    <article className="mx-auto flex w-full max-w-2xl flex-col gap-12 px-4 mt-8 pt-24 sm:px-6">
      <title>{`${document.title} · PhishAI`}</title>
      <meta name="description" content={document.description} />
      <Canonical path={document.path} />
      <header className="flex flex-col gap-4">
        <h1 className="heading-3 sm:heading-2">{document.title}</h1>
        <p className="body-3">{document.intro}</p>
        <p className="caption-2 text-ink-muted">Last updated {document.updated}</p>
      </header>
      {document.sections.map((section) => (
        <section key={section.heading} className="flex flex-col gap-3">
          <h2 className="heading-6">{section.heading}</h2>
          {section.paragraphs.map((paragraph) => (
            <p key={paragraphKey(paragraph)} className="body-3">
              <Text paragraph={paragraph} />
            </p>
          ))}
        </section>
      ))}
      <Link to="/" className="text-link self-start body-5">
        Back to home
      </Link>
    </article>
  )
}
