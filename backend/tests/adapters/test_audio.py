import io
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError
from botocore.response import StreamingBody
from botocore.stub import Stubber
from mypy_boto3_s3 import S3Client

from phishai.adapters.audio import PollyAudioStore, audio_key
from tests.conftest import BUCKET, REGION

MP3 = b"ID3\x04fake-mp3-bytes"
S3_CONFIG = Config(signature_version="s3v4")


def _store(s3: S3Client) -> tuple[PollyAudioStore, Stubber]:
    client = boto3.client("polly", region_name=REGION)
    stubber = Stubber(client)
    stubber.activate()
    store = PollyAudioStore(
        client, s3, bucket=BUCKET, voice_id="Ruth", engine="generative", url_ttl_seconds=300
    )
    return store, stubber


def test_audio_key_is_scoped_to_the_user() -> None:
    assert audio_key("user-1", "scenario-1") == "audio/user-1/scenario-1.mp3"


def test_exists_is_false_until_synthesized(s3: S3Client) -> None:
    store, stubber = _store(s3)
    key = audio_key("user-1", "scenario-1")
    assert store.exists("user-1", "scenario-1") is False
    stubber.add_response(
        "synthesize_speech",
        {"AudioStream": StreamingBody(io.BytesIO(MP3), len(MP3)), "ContentType": "audio/mpeg"},
        {"Engine": "generative", "VoiceId": "Ruth", "OutputFormat": "mp3", "Text": "Hello there."},
    )
    store.synthesize("user-1", "scenario-1", "Hello there.")
    stubber.assert_no_pending_responses()
    assert store.exists("user-1", "scenario-1") is True
    stored = s3.get_object(Bucket=BUCKET, Key=key)
    assert stored["Body"].read() == MP3
    assert stored["ContentType"] == "audio/mpeg"


def test_presigned_url_targets_the_object_with_the_configured_ttl(aws: None) -> None:
    store, _ = _store(boto3.client("s3", region_name=REGION, config=S3_CONFIG))
    url = store.presign("user-1", "scenario-1")
    parts = urlsplit(url)
    assert parts.scheme == "https"
    assert parts.path.endswith("/audio/user-1/scenario-1.mp3")
    assert parse_qs(parts.query)["X-Amz-Expires"] == ["300"]
    assert store.url_ttl_seconds == 300


def test_polly_throttling_propagates_and_nothing_is_stored(s3: S3Client) -> None:
    store, stubber = _store(s3)
    stubber.add_client_error(
        "synthesize_speech", service_error_code="ThrottlingException", http_status_code=400
    )
    with pytest.raises(ClientError):
        store.synthesize("user-1", "scenario-2", "Hello there.")
    assert store.exists("user-1", "scenario-2") is False


def test_exists_propagates_errors_other_than_not_found() -> None:
    s3 = boto3.client("s3", region_name=REGION)
    s3_stub = Stubber(s3)
    s3_stub.add_client_error("head_object", service_error_code="403", http_status_code=403)
    s3_stub.activate()
    store = PollyAudioStore(
        boto3.client("polly", region_name=REGION),
        s3,
        bucket=BUCKET,
        voice_id="Ruth",
        engine="generative",
        url_ttl_seconds=300,
    )
    with pytest.raises(ClientError):
        store.exists("x", "y")
