/// <reference types="vite/client" />

// Declaration merging with Vite's types needs interfaces here.
/* eslint-disable @typescript-eslint/consistent-type-definitions */
interface ImportMetaEnv {
  /** Base URL of the PhishAI API, for example https://api.example.com. Required. */
  readonly VITE_API_URL?: string
  /** Public origin of the site, for example https://phishai.co. Required. */
  readonly VITE_SITE_URL?: string
  /** Origins of the presigned call audio URLs, separated by spaces. Required. */
  readonly VITE_AUDIO_MEDIA_ORIGINS?: string
  /** Environment name set by Terraform, `prod` or another such as `dev`. Required. */
  readonly VITE_ENVIRONMENT?: string
  /** Cognito settings. Set all three to enable accounts, or none to run the public demo only. */
  readonly VITE_COGNITO_USER_POOL_ID?: string
  readonly VITE_COGNITO_CLIENT_ID?: string
  readonly VITE_AWS_REGION?: string
  /** open or waitlist (Terraform's signup_mode). Required. */
  readonly VITE_SIGNUP_MODE?: string
  /** on, or unset (Terraform's team_mode_enabled). Unset leaves every team page out of the build. */
  readonly VITE_TEAM_MODE?: string
  /** google, apple or both, or unset (Terraform's google_sign_in_enabled and apple_sign_in_enabled). Unset leaves the feature out of the build. */
  readonly VITE_SOCIAL_SIGN_IN?: string
  /** The Cognito domain those sign-ins go through. Set with VITE_SOCIAL_SIGN_IN. */
  readonly VITE_COGNITO_OAUTH_DOMAIN?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
