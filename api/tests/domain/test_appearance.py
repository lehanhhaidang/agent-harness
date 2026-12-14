"""Tests for deployment appearance normalization and serialization."""

import pytest

from domain.appearance import (
    DeploymentAppearance,
    InvalidAppearanceError,
    appearance_from_dict,
    appearance_to_dict,
    normalize_appearance,
)


def test_normalize_trims_and_lowercases_hex() -> None:
    result = normalize_appearance(
        DeploymentAppearance(
            theme="dark",
            accent_color="  #4F6EF7 ",
            title="  Support Assistant  ",
            subtitle="   ",
            welcome_message=" Hi there! ",
            starter_prompts=("  First? ", "", "  Second? "),
            launcher_style="circle",
            launcher_label=" Ask AI ",
            position="left",
            radius="lg",
        )
    )
    assert result.accent_color == "#4f6ef7"
    assert result.title == "Support Assistant"
    assert result.subtitle is None
    assert result.welcome_message == "Hi there!"
    assert result.starter_prompts == ("First?", "Second?")
    assert result.launcher_label == "Ask AI"


def test_rejects_invalid_hex_and_excess_starters() -> None:
    with pytest.raises(InvalidAppearanceError):
        normalize_appearance(DeploymentAppearance(accent_color="blue"))
    with pytest.raises(InvalidAppearanceError):
        normalize_appearance(DeploymentAppearance(starter_prompts=("a", "b", "c", "d", "e")))


def test_round_trip_dict_handles_empty_and_partial() -> None:
    assert appearance_from_dict(None) == DeploymentAppearance()
    assert appearance_from_dict({}) == DeploymentAppearance()
    sample = DeploymentAppearance(theme="light", accent_color="#10b981", starter_prompts=("Hello?",))
    assert appearance_from_dict(appearance_to_dict(sample)) == sample
