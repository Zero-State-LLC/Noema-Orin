"""Explicit synthetic targets; no network configuration or fallback."""


def select(profile: object) -> str | None:
    """Return a safe refusal code, or None for the only runnable profile."""
    if type(profile) is not str:
        return "INVALID_PROFILE"
    if profile == "hosted":
        return None
    if profile == "offline-spark":
        # Authority is resolved by Noema-Specs ADR-013 / D-082 (scoped strictly to
        # non-canonical `offline.spark.*`), while live Spark hardware remains
        # unreachable; preserve the frozen refusal code until hardware attaches.
        return "BLOCKED_SPEC_DEFECT"
    return "INVALID_PROFILE"
