"""The one place that decides whether a Claude teammate has the built-in advisor."""

# A same-family advisor is off by design: it is meant to be stronger, and it re-reads the whole transcript on every
# consult.
FAMILIES = ("opus", "sonnet", "haiku", "fable")


def advisor_family(model):
    """The model's family, matched case-insensitively as a substring, or "" when none matches."""
    lowered = model.lower()
    return next((f for f in FAMILIES if f in lowered), "")


def advisor_same_family(model, advisor):
    family = advisor_family(model)
    return bool(family) and family == advisor_family(advisor)
