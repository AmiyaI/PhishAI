"""Render the demo call recordings with Amazon Polly (generative engine, us-east-1).

Usage: python generate_demo_audio.py --confirm-cost [--force]

Each voice scenario in the demo pool is spoken from its exact transcript, in the voice
named in demo_voices.json, and saved as frontend/public/voiceovers/<scenario id>.mp3.
A fingerprint of what was rendered (the exact transcript, the voice, the engine and the
output settings) is stored next to the voice. A recording whose fingerprint no longer
matches is stale: this script renders it again, and a unit test fails until it has.

This makes one billed SynthesizeSpeech call per scenario whose audio is missing or
stale (all of them with --force), using the default AWS profile through the aws CLI.
"""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from phishai.domain.demo import load_demo_pool
from phishai.domain.models import ScenarioType, VoiceContent

REGION = "us-east-1"
ENGINE = "generative"
OUTPUT_FORMAT = "mp3"
TEXT_TYPE = "text"
POLLY_TEXT_LIMIT = 3000  # billed characters per SynthesizeSpeech call
MAPPING = Path(__file__).resolve().with_name("demo_voices.json")
VOICEOVERS = Path(__file__).resolve().parents[2] / "frontend" / "public" / "voiceovers"


def _synthesize(text: str, voice: str, output: Path) -> None:
    command = [
        "aws", "polly", "synthesize-speech",
        "--region", REGION, "--engine", ENGINE, "--voice-id", voice,
        "--output-format", OUTPUT_FORMAT, "--text-type", TEXT_TYPE, "--text", text,
        str(output),
    ]  # fmt: skip
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)  # noqa: S603


def fingerprint(text: str, voice: str) -> str:
    """Identifies a recording by everything that decides how it sounds."""
    rendered = {
        "engine": ENGINE,
        "outputFormat": OUTPUT_FORMAT,
        "text": text,
        "textType": TEXT_TYPE,
        "voice": voice,
    }
    return hashlib.sha256(json.dumps(rendered, sort_keys=True).encode()).hexdigest()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--confirm-cost", action="store_true", help="acknowledge that this makes billed Polly calls"
    )
    parser.add_argument(
        "--force", action="store_true", help="regenerate every recording, not only stale ones"
    )
    args = parser.parse_args(argv)
    if not args.confirm_cost:
        sys.stderr.write(
            "Refusing to run: this makes billed Amazon Polly calls. "
            "Pass --confirm-cost to proceed.\n"
        )
        return 2

    mapping: dict[str, dict[str, str]] = json.loads(MAPPING.read_text())
    scenarios = [s for s in load_demo_pool() if s.type is ScenarioType.VOICE]
    if {s.id for s in scenarios} != set(mapping):
        sys.stderr.write("demo_voices.json must list exactly the demo voice scenarios.\n")
        return 1

    VOICEOVERS.mkdir(parents=True, exist_ok=True)
    for scenario in sorted(scenarios, key=lambda s: s.id):
        content = scenario.content
        if not isinstance(content, VoiceContent):
            raise TypeError(f"{scenario.id} is not a voice scenario")
        text = content.transcript
        if len(text) > POLLY_TEXT_LIMIT:
            sys.stderr.write(f"{scenario.id}: transcript is over {POLLY_TEXT_LIMIT} characters.\n")
            return 1
        entry = mapping[scenario.id]
        digest = fingerprint(text, entry["voice"])
        output = VOICEOVERS / f"{scenario.id}.{OUTPUT_FORMAT}"
        if not args.force and output.exists() and entry.get("renderSha256") == digest:
            sys.stdout.write(f"{scenario.id}: up to date\n")
            continue
        _synthesize(text, entry["voice"], output)
        entry["renderSha256"] = digest
        MAPPING.write_text(
            json.dumps(mapping, indent=2) + "\n"
        )  # keep progress if a later call fails
        sys.stdout.write(f"{scenario.id}: {entry['voice']}, {len(text)} characters\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
