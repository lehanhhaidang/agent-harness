"""Visual customization for embeddable chat widgets and standalone chat pages."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

AppearanceTheme = Literal["auto", "light", "dark"]
LauncherStyle = Literal["pill", "circle"]
LauncherPosition = Literal["right", "left"]
WidgetRadius = Literal["sm", "md", "lg"]

THEMES: frozenset[str] = frozenset({"auto", "light", "dark"})
LAUNCHER_STYLES: frozenset[str] = frozenset({"pill", "circle"})
POSITIONS: frozenset[str] = frozenset({"right", "left"})
RADII: frozenset[str] = frozenset({"sm", "md", "lg"})

MAX_TITLE_LENGTH = 80
MAX_SUBTITLE_LENGTH = 140
MAX_WELCOME_LENGTH = 400
MAX_STARTER_COUNT = 4
MAX_STARTER_LENGTH = 160
MAX_LAUNCHER_LABEL_LENGTH = 32

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class InvalidAppearanceError(ValueError):
    """Raised when a caller submits an invalid appearance setting."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True, slots=True)
class DeploymentAppearance:
    """Admin-configured theme, copy, starter prompts, and widget launcher style."""

    theme: AppearanceTheme = "auto"
    accent_color: str | None = None
    title: str | None = None
    subtitle: str | None = None
    welcome_message: str | None = None
    starter_prompts: tuple[str, ...] = ()
    launcher_style: LauncherStyle = "pill"
    launcher_label: str | None = None
    position: LauncherPosition = "right"
    radius: WidgetRadius = "md"


def _trim(value: str | None, *, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise InvalidAppearanceError(f"{field} must be at most {max_length} characters.")
    return cleaned


def _check_color(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _HEX_COLOR_RE.match(cleaned):
        raise InvalidAppearanceError("Accent color must be a 6-digit hex color like #4f6ef7.")
    return cleaned.lower()


def normalize_appearance(value: DeploymentAppearance) -> DeploymentAppearance:
    """Trim strings, validate color/enums/lengths, and drop blank starter prompts."""
    if value.theme not in THEMES:
        raise InvalidAppearanceError("Theme must be auto, light, or dark.")
    if value.launcher_style not in LAUNCHER_STYLES:
        raise InvalidAppearanceError("Launcher style must be pill or circle.")
    if value.position not in POSITIONS:
        raise InvalidAppearanceError("Position must be right or left.")
    if value.radius not in RADII:
        raise InvalidAppearanceError("Radius must be sm, md, or lg.")
    starters: list[str] = []
    for raw in value.starter_prompts:
        cleaned = raw.strip()
        if not cleaned:
            continue
        if len(cleaned) > MAX_STARTER_LENGTH:
            raise InvalidAppearanceError(f"Each starter prompt must be at most {MAX_STARTER_LENGTH} characters.")
        starters.append(cleaned)
    if len(starters) > MAX_STARTER_COUNT:
        raise InvalidAppearanceError(f"At most {MAX_STARTER_COUNT} starter prompts are allowed.")
    return DeploymentAppearance(
        theme=value.theme,
        accent_color=_check_color(value.accent_color),
        title=_trim(value.title, field="title", max_length=MAX_TITLE_LENGTH),
        subtitle=_trim(value.subtitle, field="subtitle", max_length=MAX_SUBTITLE_LENGTH),
        welcome_message=_trim(value.welcome_message, field="welcome_message", max_length=MAX_WELCOME_LENGTH),
        starter_prompts=tuple(starters),
        launcher_style=value.launcher_style,
        launcher_label=_trim(value.launcher_label, field="launcher_label", max_length=MAX_LAUNCHER_LABEL_LENGTH),
        position=value.position,
        radius=value.radius,
    )


def appearance_from_dict(raw: Mapping[str, Any] | None) -> DeploymentAppearance:
    """Read stored JSON appearance defensively, falling back to defaults for missing keys."""
    if not raw:
        return DeploymentAppearance()
    theme = raw.get("theme")
    launcher_style = raw.get("launcher_style")
    position = raw.get("position")
    radius = raw.get("radius")
    raw_starters = raw.get("starter_prompts")
    starters = (
        tuple(item for item in raw_starters if isinstance(item, str) and item.strip())[:MAX_STARTER_COUNT]
        if isinstance(raw_starters, list)
        else ()
    )
    return DeploymentAppearance(
        theme=cast(AppearanceTheme, theme) if theme in THEMES else "auto",
        accent_color=raw.get("accent_color") if isinstance(raw.get("accent_color"), str) else None,
        title=raw.get("title") if isinstance(raw.get("title"), str) else None,
        subtitle=raw.get("subtitle") if isinstance(raw.get("subtitle"), str) else None,
        welcome_message=raw.get("welcome_message") if isinstance(raw.get("welcome_message"), str) else None,
        starter_prompts=starters,
        launcher_style=cast(LauncherStyle, launcher_style) if launcher_style in LAUNCHER_STYLES else "pill",
        launcher_label=raw.get("launcher_label") if isinstance(raw.get("launcher_label"), str) else None,
        position=cast(LauncherPosition, position) if position in POSITIONS else "right",
        radius=cast(WidgetRadius, radius) if radius in RADII else "md",
    )


def appearance_to_dict(value: DeploymentAppearance) -> dict[str, Any]:
    """Serialize normalized appearance to a plain JSON dict for database storage."""
    return {
        "theme": value.theme,
        "accent_color": value.accent_color,
        "title": value.title,
        "subtitle": value.subtitle,
        "welcome_message": value.welcome_message,
        "starter_prompts": list(value.starter_prompts),
        "launcher_style": value.launcher_style,
        "launcher_label": value.launcher_label,
        "position": value.position,
        "radius": value.radius,
    }
