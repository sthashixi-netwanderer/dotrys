"""Validated public contracts. No raw downloader flags are accepted."""

import re
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .security import safe_filename, validate_url

COLLECTION_ID = re.compile(r"^[A-Za-z0-9_-]{2,64}$")


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=8192)
    mode: Literal["auto", "media", "file"] = "auto"
    quality: Literal["best", "2160", "1080", "720", "480", "audio"] = "best"
    playlist: bool = False
    subtitles: bool = False
    filename: str | None = Field(default=None, max_length=180)
    rate_limit: int | None = Field(default=None, ge=0, le=1_000_000_000)
    priority: int = Field(default=0, ge=-10, le=10)
    scheduled_at: datetime | None = None
    collection_id: str | None = None
    collection_kind: Literal["tiktok-shortdrama", "youtube-playlist"] | None = None
    collection_title: str | None = Field(default=None, max_length=300)
    episode: int | None = Field(default=None, ge=1, le=200)

    @field_validator("url")
    @classmethod
    def url_valid(cls, value: str) -> str:
        return validate_url(value)

    @field_validator("filename")
    @classmethod
    def filename_valid(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if value in {".", ".."} or "/" in value or "\\" in value:
            raise ValueError("Filename must be a single name, not a path")
        return safe_filename(value)

    @field_validator("scheduled_at")
    @classmethod
    def schedule_valid(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Scheduled time must include a timezone")
        return value.astimezone(UTC) if value else None

    @field_validator("collection_id")
    @classmethod
    def collection_id_valid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not COLLECTION_ID.fullmatch(value) or (value.isdigit() and not 6 <= len(value) <= 25):
            raise ValueError("Invalid collection id")
        return value

    @model_validator(mode="after")
    def collection_consistent(self):
        if self.episode is not None and not self.collection_id:
            raise ValueError("An episode number requires a collection id")
        if self.collection_kind is not None and not self.collection_id:
            raise ValueError("A collection kind requires a collection id")
        return self


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_concurrent: int = Field(default=3, ge=1, le=8)
    rate_limit: int = Field(default=0, ge=0, le=1_000_000_000)


class ProbeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=8192)
    mode: Literal["auto", "media", "file"] = "auto"
    playlist: bool = False

    @field_validator("url")
    @classmethod
    def url_valid(cls, value: str) -> str:
        return validate_url(value)


class CookieInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=512 * 1024)
    merge: bool = True
