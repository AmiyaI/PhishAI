import { useId } from 'react'
import { Questions } from '../../components/Questions.tsx'
import { faqPage, jsonLdText } from '../../site/seo/structuredData.ts'
import { SplitSection } from './SplitSection.tsx'

/** Questions and answers a reader can open, with the same text as FAQPage markup beside them. */
export function QuestionList({ title, items }: { title: string; items: readonly { question: string; answer: string }[] }) {
  const id = useId()
  return (
    <SplitSection id={id} title={title}>
      <script type="application/ld+json">{jsonLdText(faqPage(items))}</script>
      <Questions items={items} />
    </SplitSection>
  )
}
