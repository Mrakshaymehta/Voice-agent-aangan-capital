"""pytest wrapper over the full scenario matrix in scenario_runner.py."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from scenario_runner import SCENARIOS  # noqa: E402


@pytest.mark.parametrize(
    "name,builder,expected",
    SCENARIOS,
    ids=[s[0] for s in SCENARIOS],
)
def test_scenario(name, builder, expected):
    session = builder()
    actual = session.last.status if session.last else None
    assert actual == expected, f"{name}: expected {expected}, got {actual}"
