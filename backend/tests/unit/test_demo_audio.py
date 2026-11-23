"""The demo's call recordings stay in step with their transcripts.

Audio is rendered by backend/scripts/generate_demo_audio.py, which records the voice
and a hash of the exact transcript spoken in backend/scripts/demo_voices.json.
"""

import hashlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from phishai.domain.demo import load_demo_pool
from phishai.domain.models import Scenario, ScenarioType, VoiceContent

BACKEND = Path(__file__).resolve().parents[2]
VOICEOVERS = BACKEND.parent / "frontend" / "public" / "voiceovers"
MAPPING = json.loads((BACKEND / "scripts" / "demo_voices.json").read_text())
VOICE_SCENARIOS = [s for s in load_demo_pool() if s.type is ScenarioType.VOICE]
POLLY_TEXT_LIMIT = 3000
GENERATIVE_EN_US_VOICES = {
    "Danielle",
    "Joanna",
    "Kenneth",
    "Matthew",
    "Nate",
    "Ruth",
    "Salli",
    "Stephen",
    "Tiffany",
}


def _content(scenario: Scenario) -> VoiceContent:
    assert isinstance(scenario.content, VoiceContent)
    return scenario.content


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "generate_demo_audio", BACKEND / "scripts" / "generate_demo_audio.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_there_are_demo_voice_scenarios() -> None:
    assert len(VOICE_SCENARIOS) == 5


@pytest.mark.parametrize("scenario", VOICE_SCENARIOS, ids=lambda s: s.id)
def test_every_voice_scenario_points_at_its_recording(scenario: Scenario) -> None:
    assert _content(scenario).audio_url == f"/voiceovers/{scenario.id}.mp3"


@pytest.mark.parametrize("scenario", VOICE_SCENARIOS, ids=lambda s: s.id)
def test_recording_exists_and_is_an_mp3(scenario: Scenario) -> None:
    data = (VOICEOVERS / f"{scenario.id}.mp3").read_bytes()
    assert len(data) > 10_000
    # An MP3 starts with an ID3 tag or an MPEG frame sync.
    assert data[:3] == b"ID3" or (data[0] == 0xFF and data[1] & 0xE0 == 0xE0)


def test_no_orphan_files_in_the_voiceovers_folder() -> None:
    assert {p.name for p in VOICEOVERS.iterdir()} == {f"{s.id}.mp3" for s in VOICE_SCENARIOS}


def test_mapping_covers_exactly_the_voice_scenarios() -> None:
    assert set(MAPPING) == {s.id for s in VOICE_SCENARIOS}


def test_voices_are_generative_en_us_and_varied() -> None:
    voices = [entry["voice"] for entry in MAPPING.values()]
    assert set(voices) <= GENERATIVE_EN_US_VOICES
    assert len(set(voices)) == len(voices)


@pytest.mark.parametrize("scenario", VOICE_SCENARIOS, ids=lambda s: s.id)
def test_audio_was_rendered_from_the_current_transcript(scenario: Scenario) -> None:
    digest = hashlib.sha256(_content(scenario).transcript.encode()).hexdigest()
    assert MAPPING[scenario.id]["transcriptSha256"] == digest, (
        f"{scenario.id}: the transcript changed; "
        "run backend/scripts/generate_demo_audio.py --confirm-cost"
    )


def test_transcripts_fit_pollys_billed_character_limit() -> None:
    assert all(len(_content(s).transcript) <= POLLY_TEXT_LIMIT for s in VOICE_SCENARIOS)


def test_script_refuses_to_run_without_confirming_the_cost(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _script().main([]) == 2
    assert "--confirm-cost" in capsys.readouterr().err
