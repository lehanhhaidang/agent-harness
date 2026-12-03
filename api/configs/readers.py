"""Optional document readers the operator runs next to the harness (compose profiles `docling`, `unstructured`).

Operator-level: workspaces cannot change these. Empty URLs mean the reader is not installed.
These services are trusted infrastructure on the private network, so they are reached with a
plain HTTP client at the configured URL, not through the guarded outbound client.
"""

from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode


class ReaderSettings(BaseSettings):
    DOCLING_SERVE_URL: str | None = Field(
        default=None, description="Base URL of docling-serve, for example http://docling:5001. Empty: not installed."
    )
    DOCLING_SERVE_API_KEY: SecretStr | None = Field(default=None, description="Sent as X-Api-Key when set.")
    DOCLING_OCR_PRESET: str | None = Field(
        default=None,
        description=(
            "Docling OCR engine preset (auto, easyocr, rapidocr, ...). Empty: auto. Measured on scans: auto reads "
            "Chinese and Japanese but drops Vietnamese tone marks; easyocr with vi,en reads Vietnamese but not "
            "Chinese or Japanese. Unstructured (Tesseract) reads all four."
        ),
    )
    DOCLING_OCR_LANGUAGES: Annotated[tuple[str, ...], NoDecode] = Field(
        default=(),
        description="OCR languages for Docling, comma separated (engine codes). Empty: the engine's default.",
    )
    DOCLING_TIMEOUT_SECONDS: int = Field(default=1800, gt=0, description="Longest wait for one document.")
    UNSTRUCTURED_API_URL: str | None = Field(
        default=None,
        description="Base URL of unstructured-api, for example http://unstructured:8000. Empty: not installed.",
    )
    UNSTRUCTURED_API_KEY: SecretStr | None = Field(default=None, description="Sent as unstructured-api-key when set.")
    UNSTRUCTURED_LANGUAGES: Annotated[tuple[str, ...], NoDecode] = Field(
        default=("vie", "eng", "chi_sim", "chi_tra", "jpn"),
        description="OCR languages for Unstructured (Tesseract codes), comma separated.",
    )
    UNSTRUCTURED_TIMEOUT_SECONDS: int = Field(default=900, gt=0, description="Longest wait for one document.")

    @field_validator("DOCLING_OCR_LANGUAGES", "UNSTRUCTURED_LANGUAGES", mode="before")
    @classmethod
    def _split(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",") if part.strip())
        return value

    @field_validator(
        "DOCLING_SERVE_URL",
        "UNSTRUCTURED_API_URL",
        "DOCLING_SERVE_API_KEY",
        "UNSTRUCTURED_API_KEY",
        "DOCLING_OCR_PRESET",
        mode="before",
    )
    @classmethod
    def _empty_means_unset(cls, value: object) -> object:
        return None if value == "" else value
