import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { EnvironmentContext } from '../config/environmentContext.ts'
import { EnvironmentBadge } from './EnvironmentBadge.tsx'

function show(environment: { name: string; production: boolean } | null) {
  return render(
    <EnvironmentContext value={environment}>
      <EnvironmentBadge />
    </EnvironmentContext>,
  )
}

describe('EnvironmentBadge', () => {
  it('marks a non production site with its capitalised name and an accessible label', () => {
    show({ name: 'dev', production: false })
    expect(screen.getByText('Dev', { selector: '[aria-hidden]' })).toBeInTheDocument()
    expect(screen.getByText('Dev site, not the real PhishAI')).toBeInTheDocument()
  })

  it('shows nothing on production', () => {
    const { container } = show({ name: 'prod', production: true })
    expect(container).toBeEmptyDOMElement()
  })

  it('shows nothing when no environment was provided', () => {
    const { container } = show(null)
    expect(container).toBeEmptyDOMElement()
  })
})
