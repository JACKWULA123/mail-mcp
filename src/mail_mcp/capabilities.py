"""Capability model.

A tool is only registered / allowed when the target account grants the matching
capability. The whole point is that SEND/MODIFY code can already exist in providers
while staying unreachable until an account opts in via config.

Current default for every account: {READ, DRAFT}.
"""

from __future__ import annotations

from enum import StrEnum


class Capability(StrEnum):
    READ = "read"
    DRAFT = "draft"
    SEND = "send"
    MODIFY = "modify"  # delete / label / move / mark-read, etc.


DEFAULT_CAPABILITIES: frozenset[Capability] = frozenset({Capability.READ, Capability.DRAFT})


def parse_capabilities(values: list[str] | None) -> frozenset[Capability]:
    """Parse capability strings from config into a validated set.

    Unknown strings raise ValueError so a typo in config is caught early rather
    than silently dropping a permission.
    """
    if not values:
        return DEFAULT_CAPABILITIES
    result: set[Capability] = set()
    for v in values:
        try:
            result.add(Capability(v.strip().lower()))
        except ValueError as exc:
            valid = ", ".join(c.value for c in Capability)
            raise ValueError(f"unknown capability {v!r}; valid values: {valid}") from exc
    return frozenset(result)
