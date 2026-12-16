
from datetime import datetime


def parse_log(raw_log: str) -> dict:

    # Remove unnecessary whitespace.
    # Split only 3 times to preserve the entire error message.
    parts = raw_log.strip().split(maxsplit=3)

    # A valid log must contain exactly four components:
    # timestamp, level, service and message.
    if len(parts) != 4:
        raise ValueError("Invalid log format")

    # Unpack the four components.
    timestamp, level, service, message = parts

    # Validate the log level.
    # Only these three levels are supported currently.
    if level not in {"INFO", "WARN", "ERROR"}:
        raise ValueError("Invalid log level")

    # Validate the timestamp.
    # Replace Z with +00:00, which represents UTC.
    try:
        parsed_time = datetime.fromisoformat(
            timestamp.replace("Z", "+00:00")
        )

    except ValueError as exc:
        raise ValueError("Invalid timestamp") from exc

    # Ensure the timestamp contains timezone information.
    # This helps us compare logs from different timezones.
    if parsed_time.utcoffset() is None:
        raise ValueError("Timestamp must include timezone")

    # Return the structured log as a dictionary.
    return {
        "timestamp": timestamp,
        "level": level,
        "service": service,
        "message": message,
    }
