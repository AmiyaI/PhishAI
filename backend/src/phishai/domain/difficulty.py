"""Per channel difficulty as a staircase over the learner's most recent outcomes.

Difficulty rises after at least four correct answers out of the last five and
falls after three misses inside the window. Each change starts a fresh window
so one streak moves the level by one step only.
"""

MIN_DIFFICULTY = 1
MAX_DIFFICULTY = 5
INITIAL_DIFFICULTY = MIN_DIFFICULTY
WINDOW = 5
_RISE_AT_CORRECT = 4
_FALL_AT_MISSES = 3


def next_difficulty(
    difficulty: int, window: tuple[bool, ...], *, correct: bool
) -> tuple[int, tuple[bool, ...]]:
    """Return the new difficulty and outcome window after one graded attempt."""
    if not MIN_DIFFICULTY <= difficulty <= MAX_DIFFICULTY:
        raise ValueError(f"difficulty must be between {MIN_DIFFICULTY} and {MAX_DIFFICULTY}")
    outcomes = (*window, correct)[-WINDOW:]
    if len(outcomes) == WINDOW and sum(outcomes) >= _RISE_AT_CORRECT:
        return min(MAX_DIFFICULTY, difficulty + 1), ()
    if outcomes.count(False) >= _FALL_AT_MISSES:
        return max(MIN_DIFFICULTY, difficulty - 1), ()
    return difficulty, outcomes
