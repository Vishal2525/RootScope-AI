
import pytest

# Import the function that we want to test.
from log_parser import parse_log


# TEST 1: Verify that a valid log is parsed correctly.
def test_valid_log():

    raw = (
        "2026-12-09T10:00:03Z ERROR payment-service "
        "Redis connection timeout"
    )

    # Expected structured dictionary.
    expected = {
        "timestamp": "2026-12-09T10:00:03Z",
        "level": "ERROR",
        "service": "payment-service",
        "message": "Redis connection timeout",
    }

    # The test passes if actual output equals expected output.
    assert parse_log(raw) == expected


# TESTS 2-6: Verify different types of malformed logs.
# Parametrize runs the same test for every input below.
@pytest.mark.parametrize("raw", [

    # Empty input.
    "",

    # Missing error message.
    "2026-12-09T10:00:03Z ERROR payment-service",

    # Invalid log level.
    "2026-12-09T10:00:03Z BAD payment-service Timeout",

    # Invalid timestamp.
    "invalid-date ERROR payment-service Timeout",

    # Missing timezone information.
    "2026-12-09T10:00:03 ERROR payment-service Timeout",
])
def test_invalid_log(raw):

    # The test passes only if parse_log raises ValueError.
    with pytest.raises(ValueError):
        parse_log(raw)
