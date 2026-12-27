import { useLocation } from 'react-router'
import { useAuth } from '../../auth/useAuth.ts'
import { useEnvironment } from '../../config/environmentContext.ts'
import { useSignupMode } from '../signupMode.ts'
import { useSiteUrl } from '../siteUrl.ts'
import { useTeamFeature } from '../teamFeature.ts'
import { NOT_FOUND_INPUT, headInput, headTags, type HeadInput } from './head.ts'
import { findPage } from './pages.ts'
import { jsonLdText, pageStructuredData } from './structuredData.ts'

/**
 * The head tags and structured data of the public page at the current address, from the
 * one page list (pages.ts). React hoists the tags into the document head; the build wrote
 * the same tags into the prerendered file (scripts/prerender.ts), so nothing changes when
 * the app takes over, and a client side move to another page updates them.
 */
export function Seo() {
  const { pathname } = useLocation()
  const siteUrl = useSiteUrl()
  const production = useEnvironment()?.production ?? false
  const signupMode = useSignupMode()
  // The build has no sign in configured when the session can never be read (the same on the build's render and the first browser render).
  const accounts = useAuth().state.status !== 'unavailable'
  const page = findPage(pathname)
  const teams = useTeamFeature() !== null
  const site = { production, signupMode, accounts, teams }
  const input: HeadInput = page ? headInput(page, site) : NOT_FOUND_INPUT
  const data = page && input.indexable ? pageStructuredData(page, siteUrl) : []
  return (
    <>
      {headTags(input, siteUrl).map((tag) => {
        if (tag.tag === 'title') return <title key="title">{tag.text}</title>
        if (tag.tag === 'link') return <link key={`link:${tag.attrs['rel'] ?? ''}`} {...tag.attrs} />
        return <meta key={`meta:${tag.attrs['name'] ?? tag.attrs['property'] ?? ''}`} {...tag.attrs} />
      })}
      {data.map((block, index) => (
        <script key={index} type="application/ld+json">
          {jsonLdText(block)}
        </script>
      ))}
    </>
  )
}
