import { ArrowRightIcon, ArrowUpRightIcon, SealCheckIcon, WarningOctagonIcon } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { CHECK_PATH } from '../../site/seo/pages.ts'
import { MadeUpFigure, PoolFigure } from './Example.tsx'
import { sourceIds, type AddressParts, type Block, type Fact, type Text } from './guide.ts'
import { SOURCES } from './sources.ts'

export function RichText({ text }: { text: Text }) {
  if (typeof text === 'string') return text
  return text.map((part) =>
    typeof part === 'string' ? (
      part
    ) : (
      <Link key={part.to} to={part.to} className="text-link">
        {part.text}
      </Link>
    ),
  )
}

/** The text, and right after it the source a reader can open. */
function FactText({ fact }: { fact: Fact }) {
  return (
    <>
      <RichText text={fact.text} />
      {sourceIds(fact.source).map((id) => {
        const source = SOURCES[id]
        return (
          <span key={id} className="caption-2">
            {' '}
            <a href={source.url} target="_blank" rel="noopener noreferrer" className="text-link inline-flex items-baseline gap-0.5">
              {source.short}
              <span className="sr-only">{`: ${source.name}, opens in a new tab`}</span>
              <ArrowUpRightIcon aria-hidden size={12} weight="bold" className="self-center" />
            </a>
          </span>
        )
      })}
    </>
  )
}

function textKey(text: Text): string {
  return typeof text === 'string' ? text : text.map((part) => (typeof part === 'string' ? part : part.text)).join('')
}

/** The part that counts, in the checker's language: solid in the verdict's colour, and neutral where it is a mailbox service's. */
const DOMAIN = {
  real: 'bg-success text-canvas',
  fake: 'bg-danger text-canvas',
  mailbox: 'bg-surface-3 text-ink',
} as const

function Address({ address }: { address: AddressParts }) {
  const Icon = address.is === 'real' ? SealCheckIcon : WarningOctagonIcon
  return (
    <li className="flex flex-col gap-2 px-4 py-4 sm:px-6">
      <p className="title-2 wrap-anywhere sm:title-1" translate="no">
        <span className="text-ink-muted">{address.before}</span>
        <mark className={`inline-block max-w-full rounded-md px-1 ${DOMAIN[address.is]}`}>{address.domain}</mark>
        <span className="text-ink-muted">{address.after}</span>
      </p>
      <p className="flex items-start gap-2 body-3">
        <Icon aria-hidden size={20} weight="fill" className={`mt-0.5 shrink-0 ${address.is === 'real' ? 'text-success' : 'text-danger'}`} />
        <span>
          <span className="title-3">{address.verdict}.</span>
          {address.why && ` ${address.why}`}
        </span>
      </p>
    </li>
  )
}

function CheckerCard() {
  return (
    <aside aria-label="Link checker" className="flex flex-col items-start gap-4 line-around py-6 sm:flex-row sm:items-center sm:justify-between sm:gap-8">
      <div className="flex flex-col gap-1">
        <p className="title-1">Have a link or a sender in front of you?</p>
        <p className="body-3 text-ink-muted">Paste it into the checker. It runs in your browser and sends nothing.</p>
      </div>
      <Link to={CHECK_PATH} className="btn btn-secondary shrink-0">
        Check a link
        <ArrowRightIcon aria-hidden size={16} weight="bold" />
      </Link>
    </aside>
  )
}

export function BlockView({ block, lit = false }: { block: Block; lit?: boolean }) {
  switch (block.kind) {
    case 'text':
      return (
        <p className="body-3 max-w-prose">
          <FactText fact={block} />
        </p>
      )
    case 'list':
      return (
        <ul className="flex max-w-prose list-disc flex-col gap-2 ps-6 body-3">
          {block.items.map((item) => (
            <li key={textKey(item.text)}>
              <FactText fact={item} />
            </li>
          ))}
        </ul>
      )
    case 'steps':
      return (
        <ol className="flex flex-col divide-y divide-line line-around">
          {block.items.map((item, index) => (
            <li key={item.title} className="flex gap-4 py-6 sm:gap-8">
              <span aria-hidden className="w-6 shrink-0 heading-5 text-ink-muted sm:w-8 sm:heading-4">
                {index + 1}
              </span>
              <div className="flex min-w-0 flex-col gap-2">
                <h3 className="title-1">{item.title}</h3>
                <p className="body-3 max-w-prose">
                  <FactText fact={item} />
                </p>
              </div>
            </li>
          ))}
        </ol>
      )
    case 'addresses':
      return (
        <figure className="flex flex-col gap-4">
          <div className="relative overflow-hidden rounded-3xl border border-line bg-surface">
            <ul className="flex flex-col divide-y divide-line">
              {block.items.map((address) => (
                <Address key={address.before + address.domain + address.after} address={address} />
              ))}
            </ul>
            {lit && <span aria-hidden className="specimen-sweep" />}
          </div>
          <figcaption className="caption-2 text-ink-muted">{block.caption}</figcaption>
        </figure>
      )
    case 'compare':
      return (
        <table className="w-full table-fixed text-start">
          <caption className="pb-4 text-start title-1">{block.caption}</caption>
          <thead>
            <tr>
              {block.columns.map((column) => (
                <th key={column} scope="col" className="line-below py-3 pe-4 text-start align-bottom title-3 text-ink-muted sm:pe-8">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row) => (
              <tr key={row[0]}>
                {row.map((cell) => (
                  <td key={cell} className="line-below py-4 pe-4 align-top body-3 sm:pe-8">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )
    case 'scenario':
      return <PoolFigure block={block} lit={lit} />
    case 'made-up':
      return <MadeUpFigure block={block} lit={lit} />
    case 'checker':
      return <CheckerCard />
  }
}
