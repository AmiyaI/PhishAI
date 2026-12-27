import { PlusIcon } from '@phosphor-icons/react'
import { useId } from 'react'
import { faqPage, jsonLdText } from '../../site/seo/structuredData.ts'

/** Questions and answers a reader can open, with the same text as FAQPage markup beside them. */
export function QuestionList({ title, items }: { title: string; items: readonly { question: string; answer: string }[] }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col gap-4">
      <script type="application/ld+json">{jsonLdText(faqPage(items))}</script>
      <h2 id={id} className="heading-5">
        {title}
      </h2>
      <div className="flex flex-col gap-2">
        {items.map((item) => (
          <details key={item.question} className="faq-item group rounded-2xl bg-surface">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-2xl px-6 py-4 title-3 transition-colors duration-300 ease-base hover:bg-surface-2">
              {item.question}
              <PlusIcon aria-hidden size={20} weight="bold" className="faq-icon shrink-0 text-ink-muted" />
            </summary>
            <p className="faq-answer max-w-prose px-6 pb-6 body-3 text-ink-muted">{item.answer}</p>
          </details>
        ))}
      </div>
    </section>
  )
}
