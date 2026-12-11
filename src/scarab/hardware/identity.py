"""Conservative, evidence-based board-family suggestions."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from scarab.hardware.models import (
    BoardProfileSpec,
    DeviceObservation,
    IdentificationConfidence,
)
from scarab.hardware.profiles import BUNDLED_PROFILES


@dataclass(frozen=True, slots=True)
class IdentificationResult:
    confidence: IdentificationConfidence
    suggested_profile_id: str | None
    evidence: tuple[str, ...]
    ambiguous: bool = False


def identify_device(
    device: DeviceObservation,
    profiles: Iterable[BoardProfileSpec] = BUNDLED_PROFILES,
) -> IdentificationResult:
    """Suggests a family only from descriptive strings; never treats IDs as identity proof."""
    descriptive = " ".join(
        value.casefold()
        for value in (device.manufacturer, device.product, device.display_name)
        if value
    )
    matches: list[tuple[str, tuple[str, ...], bool]] = []
    for profile in profiles:
        profile_text = " ".join(
            value.casefold()
            for value in (profile.name, profile.family, profile.microcontroller)
            if value
        )
        tokens = _identity_tokens(profile_text)
        evidence = tuple(
            f"OS-reported text includes '{token}'" for token in tokens if token in descriptive
        )
        if evidence:
            strong_pair = (
                bool(device.manufacturer)
                and bool(device.product)
                and any(token in device.manufacturer.casefold() for token in tokens)
                and any(token in device.product.casefold() for token in tokens)
            )
            matches.append((profile.id, evidence, strong_pair))
    if len(matches) > 1:
        return IdentificationResult(
            IdentificationConfidence.UNKNOWN,
            None,
            ("Multiple bundled profiles match the available descriptor text.",),
            ambiguous=True,
        )
    if not matches:
        return IdentificationResult(
            IdentificationConfidence.UNKNOWN,
            None,
            ("Available descriptors do not identify a supported board family.",),
        )
    profile_id, evidence, probable = matches[0]
    return IdentificationResult(
        IdentificationConfidence.PROBABLE_MATCH
        if probable
        else IdentificationConfidence.POSSIBLE_MATCH,
        profile_id,
        evidence
        + ("Descriptor strings are not proof of device authenticity; assign a profile manually.",),
    )


def _identity_tokens(profile_text: str) -> tuple[str, ...]:
    candidates = ("hiletgo", "beetle", "atmega32u4", "leonardo-compatible")
    return tuple(token for token in candidates if token in profile_text)
