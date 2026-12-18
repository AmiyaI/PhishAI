import { describe, expect, it } from 'vitest'
import { SITE_ONLY_MEDIA_POLICY, mediaPolicy } from './mediaPolicy.ts'

describe('mediaPolicy', () => {
  it('allows media from the site and exactly the configured origins', () => {
    expect(mediaPolicy(['https://b.s3.amazonaws.com', 'https://b.s3.us-east-1.amazonaws.com'])).toBe(
      "media-src 'self' https://b.s3.amazonaws.com https://b.s3.us-east-1.amazonaws.com",
    )
  })

  it('falls back to nothing wider than the site', () => {
    expect(SITE_ONLY_MEDIA_POLICY).toBe("media-src 'self'")
  })
})
