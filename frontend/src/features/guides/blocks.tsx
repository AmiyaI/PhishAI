import { ArrowRightIcon, ArrowUpRightIcon } from '@phosphor-icons/react'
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

function Address({ address }: { address: AddressParts }) {
  return (
    <li className="flex flex-col gap-2 rounded-xl bg-surface p-4">
      <p className="title-3 break-all" translate="no">
        <span className="text-ink-muted">{address.before}</span>
        <mark className="evidence inline-block max-w-full">{address.domain}</mark>
        <span className="text-ink-muted">{address.after}</span>
      </p>
      <p className="body-6 text-ink-muted">{address.whose}</p>
    </li>
  )
}

function CheckerCard() {
  return (
    <aside aria-label="Link checker" className="flex flex-col items-start gap-3 rounded-2xl bg-surface p-6 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
      <div className="flex flex-col gap-1">
        <p className="title-1">Have a link or a sender in front of you?</p>
        <p className="body-6 text-ink-muted">Paste it into the checker. It runs in your browser and sends nothing.</p>
      </div>
      <Link to={CHECK_PATH} className="btn btn-secondary shrink-0">
        Check a link
        <ArrowRightIcon aria-hidden size={16} weight="bold" />
      </Link>
    </aside>
  )
}

export function BlockView({ block }: { block: Block }) {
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
        <ol className="flex flex-col gap-2">
          {block.items.map((item, index) => (
            <li key={item.title} className="flex gap-4 rounded-2xl bg-surface p-4 sm:p-6">
              <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full bg-surface-3 title-4">
                {index + 1}
              </span>
              <div className="flex min-w-0 flex-col gap-1">
                <h3 className="title-2">{item.title}</h3>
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
        <figure className="flex flex-col gap-3">
          <ul className="flex flex-col gap-2">
            {block.items.map((address) => (
              <Address key={address.before + address.domain + address.after} address={address} />
            ))}
          </ul>
          <figcaption className="caption-2 text-ink-muted">{block.caption}</figcaption>
        </figure>
      )
    case 'compare':
      return (
        <div className="rounded-2xl bg-surface p-2 sm:p-4">
          <table className="w-full table-fixed border-separate border-spacing-2 text-start">
            <caption className="px-2 pb-2 text-start title-3">{block.caption}</caption>
            <thead>
              <tr>
                {block.columns.map((column) => (
                  <th key={column} scope="col" className="px-2 text-start align-top title-4 text-ink-muted">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row) => (
                <tr key={row[0]}>
                  {row.map((cell) => (
                    <td key={cell} className="rounded-lg bg-surface-2 p-3 align-top body-6">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    case 'scenario':
      return <PoolFigure block={block} />
    case 'made-up':
      return <MadeUpFigure block={block} />
    case 'checker':
      return <CheckerCard />
  }
}
