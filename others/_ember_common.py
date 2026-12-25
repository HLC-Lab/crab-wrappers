"""Shared parsing for the Ember MPI motifs: rank 0 prints one result line, all numbers."""


def _numbers(line):
    """The fields of `line` as floats, or None when one is not a number."""
    try:
        return [float(field) for field in line.split()]
    except ValueError:
        return None


def read_result_row(stdout, metadata):
    """The last all-number line of `stdout` as one row, its first fields in `metadata` order;
    library messages around it are ignored.

    Raises:
        ValueError: if there is no result line or it has too few fields.
    """
    rows = [numbers for line in stdout.splitlines() if (numbers := _numbers(line))]
    if not rows:
        raise ValueError("no result line after the header (the run did not finish?)")
    fields = rows[-1]
    names = [m["name"] for m in metadata]
    if len(fields) < len(names):
        raise ValueError(f"result line has {len(fields)} fields, expected {len(names)}: {fields}")
    return [dict(zip(names, fields))]
