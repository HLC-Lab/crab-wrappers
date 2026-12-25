import math


def finite(text):
    """The number in `text`; an error for anything else, also for nan and inf."""
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"{text!r} is not a finite number")
    return value
