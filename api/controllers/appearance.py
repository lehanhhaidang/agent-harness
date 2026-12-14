"""Shared Pydantic model for deployment visual appearance across console and widget endpoints."""

from pydantic import BaseModel, Field

from domain.appearance import (
    MAX_LAUNCHER_LABEL_LENGTH,
    MAX_STARTER_COUNT,
    MAX_STARTER_LENGTH,
    MAX_SUBTITLE_LENGTH,
    MAX_TITLE_LENGTH,
    MAX_WELCOME_LENGTH,
    AppearanceTheme,
    DeploymentAppearance,
    LauncherPosition,
    LauncherStyle,
    WidgetRadius,
)


class DeploymentAppearanceSchema(BaseModel):
    theme: AppearanceTheme = "auto"
    accent_color: str | None = Field(default=None, max_length=16)
    title: str | None = Field(default=None, max_length=MAX_TITLE_LENGTH)
    subtitle: str | None = Field(default=None, max_length=MAX_SUBTITLE_LENGTH)
    welcome_message: str | None = Field(default=None, max_length=MAX_WELCOME_LENGTH)
    starter_prompts: list[str] = Field(default_factory=list, max_length=MAX_STARTER_COUNT)
    launcher_style: LauncherStyle = "pill"
    launcher_label: str | None = Field(default=None, max_length=MAX_LAUNCHER_LABEL_LENGTH)
    position: LauncherPosition = "right"
    radius: WidgetRadius = "md"

    @classmethod
    def from_domain(cls, value: DeploymentAppearance) -> "DeploymentAppearanceSchema":
        return cls(
            theme=value.theme,
            accent_color=value.accent_color,
            title=value.title,
            subtitle=value.subtitle,
            welcome_message=value.welcome_message,
            starter_prompts=list(value.starter_prompts),
            launcher_style=value.launcher_style,
            launcher_label=value.launcher_label,
            position=value.position,
            radius=value.radius,
        )

    def to_domain(self) -> DeploymentAppearance:
        return DeploymentAppearance(
            theme=self.theme,
            accent_color=self.accent_color,
            title=self.title,
            subtitle=self.subtitle,
            welcome_message=self.welcome_message,
            starter_prompts=tuple(item[:MAX_STARTER_LENGTH] for item in self.starter_prompts),
            launcher_style=self.launcher_style,
            launcher_label=self.launcher_label,
            position=self.position,
            radius=self.radius,
        )
