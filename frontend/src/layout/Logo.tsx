import { Link } from 'react-router'

export function Logo({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <Link
      to="/"
      onClick={onNavigate}
      className="flex shrink-0 items-center gap-2 rounded-full pe-2 transition-opacity duration-300 ease-base hover:opacity-80"
      aria-label="PhishAI home"
    >
      <img src="/brand/logo-mark.webp" alt="" width={43} height={32} className="h-8 w-auto" />
      <span className="logo-word title-2 tracking-tight">PhishAI</span>
    </Link>
  )
}
