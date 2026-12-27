import { PlusIcon } from '@phosphor-icons/react'

/** Questions that open in place, each on its own surface. Plain disclosures, so they work with scripts off. */
export function Questions({ items }: { items: readonly { question: string; answer: string }[] }) {
  return (
    <div className="flex flex-col gap-2">
      {items.map((item) => (
        <details key={item.question} className="faq-item group rounded-2xl bg-surface">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-2xl px-6 py-4 title-2 transition-colors duration-300 ease-base hover:bg-surface-2">
            {item.question}
            <PlusIcon aria-hidden size={20} weight="bold" className="faq-icon shrink-0 text-ink-muted" />
          </summary>
          <p className="faq-answer max-w-prose px-6 pb-6 body-3 text-ink-muted">{item.answer}</p>
        </details>
      ))}
    </div>
  )
}
