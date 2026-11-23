"""Voice scenario audio: Polly synthesis cached in S3 and served by presigned URL."""

from typing import TYPE_CHECKING

from botocore.exceptions import ClientError

if TYPE_CHECKING:
    from mypy_boto3_polly import PollyClient
    from mypy_boto3_polly.literals import EngineType, VoiceIdType
    from mypy_boto3_s3 import S3Client

_NOT_FOUND = frozenset({"404", "NoSuchKey", "NotFound"})


def audio_key(user_id: str, scenario_id: str) -> str:
    return f"audio/{user_id}/{scenario_id}.mp3"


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

    def exists(self, user_id: str, scenario_id: str) -> bool:
        try:
            self._s3.head_object(Bucket=self._bucket, Key=audio_key(user_id, scenario_id))
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in _NOT_FOUND:
                return False
            raise
        return True

    def synthesize(self, user_id: str, scenario_id: str, text: str) -> None:
        """Render text synchronously and store it; the object exists once this returns."""
        speech = self._polly.synthesize_speech(
            Engine=self._engine, VoiceId=self._voice_id, OutputFormat="mp3", Text=text
        )
        with speech["AudioStream"] as stream:
            audio = stream.read()
        self._s3.put_object(
            Bucket=self._bucket,
            Key=audio_key(user_id, scenario_id),
            Body=audio,
            ContentType="audio/mpeg",
        )

    def presign(self, user_id: str, scenario_id: str) -> str:
        return self._s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": audio_key(user_id, scenario_id)},
            ExpiresIn=self._url_ttl_seconds,
        )
