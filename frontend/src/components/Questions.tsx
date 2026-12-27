import { PlusIcon } from '@phosphor-icons/react'

/** Questions that open in place, one per line. Plain disclosures, so they work with scripts off. */
export function Questions({ items }: { items: readonly { question: string; answer: string }[] }) {
  return (
    <div className="flex flex-col divide-y divide-line border-y border-line">
      {items.map((item) => (
        <details key={item.question} className="faq-item group">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-6 rounded-lg py-4 title-2 transition-colors duration-300 ease-base hover:text-accent-ink sm:py-6">
            {item.question}
            <PlusIcon aria-hidden size={20} weight="bold" className="faq-icon shrink-0 text-ink-muted" />
          </summary>
          <p className="faq-answer max-w-prose pb-6 body-3 text-ink-muted">{item.answer}</p>
        </details>
      ))}
    </div>
  )
}
