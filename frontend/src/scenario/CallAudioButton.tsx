import { PlayIcon } from '@phosphor-icons/react'
import { describeError, type ErrorCopy } from '../api/errorMessage.ts'
import { ErrorMessage } from '../components/ErrorMessage.tsx'
import type { CallAudio } from './useCallAudio.ts'

const AUDIO_ERRORS: ErrorCopy = {
  quota: {
    user: 'You have used today’s call audio. Read the transcript instead.',
    global: 'Call audio has reached today’s limit for everyone. Read the transcript instead.',
  },
  code: {
    quota_exceeded: 'Call audio has reached its daily limit. Read the transcript instead.',
    upstream_error: 'The call audio could not be made this time. Read the transcript, or try again.',
  },
  status: {
    404: 'This call is no longer available. Read the transcript instead.',
    409: 'This scenario has no call audio. Read the transcript instead.',
  },
  fallback: 'The call audio did not load. Try again.',
}

const STALE: Record<NonNullable<CallAudio['stale']>, string> = {
  expired: 'The link to this recording has expired.',
  failed: 'The recording did not load.',
}

/** Loads a call's recording on request, and again when its link went stale. */
export function CallAudioButton({ audio }: { audio: CallAudio }) {
  if (!audio.fetches) return null
  return (
    <>
      {/* Mounted with the button, so it is in place before it speaks: says the recording is ready when its player could not take focus (useCallAudio). */}
      <p className="sr-only" role="status" aria-live="polite">
        {audio.announcement}
      </p>
      {audio.needed && (
        <div className="flex flex-col items-start gap-3">
          {audio.stale && <p className="caption-2 text-ink-muted">{STALE[audio.stale]}</p>}
          <button type="button" className="btn btn-secondary btn-sm" aria-disabled={audio.pending} aria-busy={audio.pending} onClick={audio.load}>
            <PlayIcon aria-hidden size={16} weight="fill" />
            {audio.pending ? 'Loading the call' : audio.stale ? 'Load the call again' : 'Play the call'}
          </button>
          {audio.error !== null && <ErrorMessage error={describeError(audio.error, AUDIO_ERRORS)} />}
        </div>
      )}
    </>
  )
}
