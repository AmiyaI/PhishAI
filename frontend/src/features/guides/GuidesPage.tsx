import { ArrowRightIcon, LifebuoyIcon, LinkSimpleIcon } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { CHECK_PATH } from '../../site/seo/pages.ts'
import { Breadcrumbs } from '../reading/Breadcrumbs.tsx'
import { PracticeCard } from '../reading/PracticeCard.tsx'
import { guidesPage } from './content.ts'
import { GuideLink } from './GuidePage.tsx'
import { GUIDES, guidePath } from './list.ts'

/** Every guide, and the two things a visitor in a hurry came for. */
export function GuidesPage() {
  const shortcuts = [
    { Icon: LifebuoyIcon, title: guidesPage.urgentTitle, body: guidesPage.urgentBody, action: guidesPage.urgentAction, to: guidePath('clicked-a-phishing-link') },
    { Icon: LinkSimpleIcon, title: guidesPage.checkerTitle, body: guidesPage.checkerBody, action: guidesPage.checkerAction, to: CHECK_PATH },
  ]
  return (
    <div className="mx-auto mt-8 flex w-full max-w-5xl flex-col gap-16 px-4 pt-24 sm:px-6">
      <header className="flex max-w-3xl flex-col gap-4">
        <Breadcrumbs current={guidesPage.name} />
        <h1 className="heading-3 sm:heading-2">{guidesPage.title}</h1>
        <p className="title-1 text-ink-muted">{guidesPage.lead}</p>
      </header>

      <ul className="grid gap-2 md:grid-cols-2">
        {shortcuts.map(({ Icon, title, body, action, to }) => (
          <li key={to} className="flex flex-col items-start gap-4 rounded-2xl border border-line p-6">
            <div className="flex flex-col gap-2">
              <h2 className="flex items-center gap-2 title-1">
                <Icon aria-hidden size={22} weight="bold" className="shrink-0 text-accent-ink" />
                {title}
              </h2>
              <p className="body-6 text-ink-muted">{body}</p>
            </div>
            <Link to={to} className="btn btn-secondary mt-auto">
              {action}
              <ArrowRightIcon aria-hidden size={16} weight="bold" />
            </Link>
          </li>
        ))}
      </ul>

      <section aria-labelledby="all-guides" className="flex flex-col gap-4">
        <h2 id="all-guides" className="heading-5">
          All guides
        </h2>
        <ul className="grid gap-2 md:grid-cols-2">
          {GUIDES.map((guide) => (
            <li key={guide.slug}>
              <GuideLink slug={guide.slug} />
            </li>
          ))}
        </ul>
      </section>
      <PracticeCard />
    </div>
  )
}
