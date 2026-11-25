"""Speech clips: each rendered once per owner and scenario, under a claim, after its payer
was counted. Shared by a learner's own audio, a learner's request for a pool item's clip
and the scheduled filler, which renders the clip of every pooled voice item."""

from collections.abc import Callable
from datetime import datetime, timedelta

from phishai.domain.errors import NotAVoiceScenarioError, ServiceBusyError
from phishai.domain.models import Scenario, VoiceContent
from phishai.observability import error_fields, logger
from phishai.ports import AudioStore

# One synthesis per scenario. The winner of the claim synthesizes. A request that loses it
# never waits (a waiting request would hold a Lambda slot without using quota): it looks once
# more for the clip, and otherwise answers 503 with Retry-After. The claim outlives the
# function timeout (29 s), so a live synthesis is never taken over, while a crashed one
# blocks for at most this long.
AUDIO_CLAIM_SECONDS = 30
# A paid Polly call gets up to 22 s to read (wiring.UPSTREAM_READ_TIMEOUT); synthesizing
# the longest transcript (2,800 characters) takes several seconds. The client retries after
# this long, when the clip is usually there and, if not, the next try is cheap and counts
# nothing.
AUDIO_RETRY_AFTER_SECONDS = 5

type Claim = Callable[[str, datetime, datetime], bool]
type Release = Callable[[str, datetime], None]


class ClipRenderer:
    def __init__(
        self, audio: AudioStore, clock: Callable[[], datetime], new_id: Callable[[], str]
    ) -> None:
        self._audio = audio
        self._clock = clock
        self._new_id = new_id

    @property
    def audio(self) -> AudioStore:
        return self._audio

    def ensure(
        self,
        owner: str,
        scenario: Scenario,
        *,
        claim: Claim,
        release: Release,
        charge: Callable[[], None],
    ) -> bool:
        """Make sure the scenario's clip exists; True when this call rendered it. One
        request claims the work, counts its payer (`charge`, which refuses before anything
        is paid) and synthesizes; a request that finds the claim held by another is told to
        retry (ServiceBusyError), having counted nothing."""
        if not isinstance(scenario.content, VoiceContent):
            raise NotAVoiceScenarioError
        if self._audio.exists(owner, scenario.id):
            return False
        token = self._new_id()
        now = self._clock()
        if not claim(token, now, now + timedelta(seconds=AUDIO_CLAIM_SECONDS)):
            if self._audio.exists(owner, scenario.id):
                return False
            # Another request is synthesizing it right now; nothing was counted.
            raise ServiceBusyError(AUDIO_RETRY_AFTER_SECONDS)
        # Counting comes after the claim, so only the winner is charged. If any step fails
        # the claim is released so a retry is not blocked; after a success it stays until it
        # expires and the clip exists.
        try:
            # The look above can be older than the claim: a claim taken over once it
            # expired may follow a holder that saved the clip in between. Look again
            # under the claim, before anything is counted or paid.
            if self._audio.exists(owner, scenario.id):
                self._release(release, token)
                return False
            charge()
            self._audio.synthesize(owner, scenario.id, scenario.content.transcript)
        except BaseException:
            self._release(release, token)
            raise
        return True

    def _release(self, release: Release, token: str) -> None:
        try:
            release(token, self._clock())
        except Exception as error:  # noqa: BLE001 - best effort: the claim expires; keep the real error
            logger.warning("audio claim release failed", extra=error_fields(error))
