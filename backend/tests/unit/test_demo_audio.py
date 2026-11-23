"""The demo's call recordings stay in step with their transcripts.

Audio is rendered by backend/scripts/generate_demo_audio.py, which records the voice
and a fingerprint of what was rendered (the exact transcript, the voice and the engine)
in backend/scripts/demo_voices.json.
"""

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
# Every US English voice the generative engine has, as `aws polly describe-voices
# --engine generative --language-code en-US --region us-east-1` listed them on 2026-11-23.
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
def test_audio_was_rendered_from_the_current_transcript_voice_and_engine(
    scenario: Scenario,
) -> None:
    entry = MAPPING[scenario.id]
    expected = _script().fingerprint(_content(scenario).transcript, entry["voice"])
    assert entry.get("renderSha256") == expected, (
        f"{scenario.id}: the transcript, voice or engine changed; "
        "run backend/scripts/generate_demo_audio.py --confirm-cost"
    )


def test_the_fingerprint_changes_with_the_text_the_voice_and_the_engine() -> None:
    script = _script()
    base = script.fingerprint("Hello.", "Ruth")
    assert script.fingerprint("Hello!", "Ruth") != base
    assert script.fingerprint("Hello.", "Joanna") != base
    script.ENGINE = "neural"  # type: ignore[attr-defined]
    assert script.fingerprint("Hello.", "Ruth") != base


class _Rendering:
    """The script, pointed at a copy of the mapping and recordings, with Polly stubbed out."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.script = _script()
        self.mapping = tmp_path / "demo_voices.json"
        self.mapping.write_text(json.dumps(MAPPING))
        voiceovers = tmp_path / "voiceovers"
        voiceovers.mkdir()
        for scenario in VOICE_SCENARIOS:
            (voiceovers / f"{scenario.id}.mp3").write_bytes(b"ID3")
        self.calls: list[tuple[str, str]] = []
        monkeypatch.setattr(self.script, "MAPPING", self.mapping)
        monkeypatch.setattr(self.script, "VOICEOVERS", voiceovers)
        monkeypatch.setattr(
            self.script,
            "_synthesize",
            lambda _text, voice, out: self.calls.append((out.stem, voice)),
        )

    def set_voice(self, scenario_id: str, voice: str) -> None:
        mapping = json.loads(self.mapping.read_text())
        mapping[scenario_id]["voice"] = voice
        self.mapping.write_text(json.dumps(mapping))

    def run(self) -> int:
        result: int = self.script.main(["--confirm-cost"])
        return result


def test_up_to_date_recordings_are_not_rendered_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rendering = _Rendering(tmp_path, monkeypatch)
    assert rendering.run() == 0
    assert rendering.calls == []


def test_a_changed_voice_renders_that_recording_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rendering = _Rendering(tmp_path, monkeypatch)
    rendering.set_voice("demo-voice-02", "Kenneth")
    assert rendering.run() == 0
    assert rendering.calls == [("demo-voice-02", "Kenneth")]
    rendering.calls.clear()
    assert rendering.run() == 0  # the new fingerprint was saved
    assert rendering.calls == []


def test_a_changed_engine_renders_every_recording_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rendering = _Rendering(tmp_path, monkeypatch)
    monkeypatch.setattr(rendering.script, "ENGINE", "long-form")
    assert rendering.run() == 0
    assert sorted(c[0] for c in rendering.calls) == sorted(s.id for s in VOICE_SCENARIOS)


def test_transcripts_fit_pollys_billed_character_limit() -> None:
    assert all(len(_content(s).transcript) <= POLLY_TEXT_LIMIT for s in VOICE_SCENARIOS)


def test_script_refuses_to_run_without_confirming_the_cost(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _script().main([]) == 2
    assert "--confirm-cost" in capsys.readouterr().err
