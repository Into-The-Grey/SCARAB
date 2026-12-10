"""Carbon productive spacing scale in logical Qt pixels."""

from types import MappingProxyType

SPACING = MappingProxyType(
    {
        "spacing-01": 2,
        "spacing-02": 4,
        "spacing-03": 8,
        "spacing-04": 12,
        "spacing-05": 16,
        "spacing-06": 24,
        "spacing-07": 32,
        "spacing-08": 40,
        "spacing-09": 48,
        "spacing-10": 64,
        "spacing-11": 80,
        "spacing-12": 96,
        "spacing-13": 160,
    }
)


def spacing(token: str) -> int:
    try:
        return SPACING[token]
    except KeyError as error:
        raise ValueError(f"Unknown Carbon spacing token: {token}") from error
