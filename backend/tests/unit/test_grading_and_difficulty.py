import pytest

from phishai.domain.demo import load_demo_pool
from phishai.domain.difficulty import INITIAL_DIFFICULTY, WINDOW, next_difficulty
from phishai.domain.grading import grade
from phishai.domain.models import Verdict

POOL = {s.id: s for s in load_demo_pool()}


def test_correct_answer_is_graded_correct_with_red_flags() -> None:
    scenario = POOL["demo-email-01"]
    result = grade(scenario, Verdict.PHISHING)
    assert result.verdict is Verdict.PHISHING
    assert result.correct is True
    assert result.answer is Verdict.PHISHING
    assert result.red_flags == scenario.red_flags
    assert result.explanation == scenario.explanation


def test_wrong_answer_still_reveals_answer_and_flags() -> None:
    scenario = POOL["demo-email-01"]
    result = grade(scenario, Verdict.LEGITIMATE)
    assert result.verdict is Verdict.LEGITIMATE
    assert result.correct is False
    assert result.answer is Verdict.PHISHING
    assert result.red_flags


def test_legitimate_scenario_graded() -> None:
    result = grade(POOL["demo-web-03"], Verdict.LEGITIMATE)
    assert result.correct is True
    assert result.red_flags == ()


def test_initial_difficulty_is_easiest() -> None:
    assert INITIAL_DIFFICULTY == 1


def test_difficulty_rises_after_four_of_five_correct_and_window_resets() -> None:
    window: tuple[bool, ...] = (True, False, True, True)
    assert next_difficulty(2, window, correct=True) == (3, ())


def test_difficulty_holds_while_window_is_filling() -> None:
    assert next_difficulty(2, (True, True), correct=True) == (2, (True, True, True))


def test_difficulty_drops_after_three_misses_in_window() -> None:
    assert next_difficulty(3, (False, True, False), correct=False) == (2, ())


def test_window_slides_when_accuracy_is_middling() -> None:
    window = (True, False, True, False, True)
    difficulty, new_window = next_difficulty(3, window, correct=True)
    assert difficulty == 3
    assert new_window == (False, True, False, True, True)
    assert len(new_window) == WINDOW


@pytest.mark.parametrize(
    ("difficulty", "window", "correct", "expected"),
    [
        (5, (True, True, True, True), True, 5),
        (1, (False, False), False, 1),
    ],
)
def test_difficulty_is_clamped(
    difficulty: int, window: tuple[bool, ...], correct: bool, expected: int
) -> None:
    assert next_difficulty(difficulty, window, correct=correct)[0] == expected


def test_out_of_range_difficulty_is_rejected() -> None:
    with pytest.raises(ValueError, match="difficulty"):
        next_difficulty(0, (), correct=True)
