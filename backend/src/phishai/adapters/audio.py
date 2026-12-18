"""Voice scenario audio: Polly synthesis cached in S3 and served by presigned URL."""

from typing import TYPE_CHECKING

from botocore.exceptions import ClientError

from phishai.adapters.upstream import upstream_call

if TYPE_CHECKING:
    from mypy_boto3_polly import PollyClient
    from mypy_boto3_polly.literals import EngineType, VoiceIdType
    from mypy_boto3_s3 import S3Client

_HTTP_NOT_FOUND = 404
# Polly refusing to render this text is a synthesis failure (502), not a defect of ours.
_SYNTHESIS_FAILURES = frozenset({"ServiceFailureException", "TextLengthExceededException"})


def audio_key(owner: str, scenario_id: str) -> str:
    """audio/<learner id>/<id>.mp3 for a learner's own scenario, a cache that expires;
    pool-audio/<use>/<id>.mp3 for a pool item (phishai.ports.pool_audio_owner), kept as
    long as the item so it is rendered once. Both prefixes are granted by IAM, and only
    audio/ expires (infra/s3.tf)."""
    pool, _, use = owner.partition("/")
    if use:
        if pool != "pool":
            raise ValueError("an audio owner is a learner id or a pool owner")
        return f"pool-audio/{use}/{scenario_id}.mp3"
    return f"audio/{owner}/{scenario_id}.mp3"


class PollyAudioStore:
    def __init__(
        self,
        polly: PollyClient,
        s3: S3Client,
        *,
        bucket: str,
        voice_id: VoiceIdType,
        engine: EngineType,
        url_ttl_seconds: int,
    ) -> None:
        self._polly = polly
        self._s3 = s3
        self._bucket = bucket
        self._voice_id = voice_id
        self._engine = engine
        self._url_ttl_seconds = url_ttl_seconds

    @property
    def url_ttl_seconds(self) -> int:
        return self._url_ttl_seconds

    def exists(self, owner: str, scenario_id: str) -> bool:
        """Only a 404 means "not cached". Any other error, such as a 403, fails the request.

        HeadObject answers 404 for a missing key only when the caller may list the bucket;
        without s3:ListBucket it answers 403, which must not be read as a miss. That check
        has no s3:prefix in its context, so the grant must not be conditioned on one.
        """
        try:
            self._s3.head_object(Bucket=self._bucket, Key=audio_key(owner, scenario_id))
        except ClientError as error:
            status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status == _HTTP_NOT_FOUND:
                return False
            raise
        return True

    def synthesize(self, owner: str, scenario_id: str, text: str) -> None:
        """Render text synchronously and store it; the object exists once this returns."""
        with upstream_call("polly", also_unavailable=_SYNTHESIS_FAILURES):
            speech = self._polly.synthesize_speech(
                Engine=self._engine, VoiceId=self._voice_id, OutputFormat="mp3", Text=text
            )
            with speech["AudioStream"] as stream:
                audio = stream.read()
        self._s3.put_object(
            Bucket=self._bucket,
            Key=audio_key(owner, scenario_id),
            Body=audio,
            ContentType="audio/mpeg",
        )

    def presign(self, owner: str, scenario_id: str) -> str:
        return self._s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": audio_key(owner, scenario_id)},
            ExpiresIn=self._url_ttl_seconds,
        )
