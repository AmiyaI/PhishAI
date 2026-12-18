import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ConfigErrorScreen } from './ConfigErrorScreen.tsx'

describe('ConfigErrorScreen', () => {
  it('names the problem instead of starting half configured', () => {
    render(<ConfigErrorScreen message="VITE_API_URL is required." />)
    expect(screen.getByRole('heading', { name: 'This site is not configured correctly' })).toBeInTheDocument()
    expect(screen.getByText('VITE_API_URL is required.')).toBeInTheDocument()
  })
})
