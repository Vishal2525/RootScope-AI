
from collections import defaultdict


def group_by_trace(logs: list) -> dict:

    # Create a dictionary that automatically initializes
    # an empty list whenever a new trace ID is encountered.
    grouped = defaultdict(list)

    # Traverse all log entries.
    for log in logs:

        # Only group logs containing a valid trace ID.
        # Logs without trace IDs cannot be correlated.
        if log.trace_id:

            # Add the log to its corresponding trace group.
            grouped[log.trace_id].append(log)

    # Sort every trace group according to its timestamp.
    # Return a normal dictionary instead of defaultdict.
    return {
        trace_id: sorted(
            entries,
            key=lambda log: log.timestamp
        )
        for trace_id, entries in grouped.items()
    }
