from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class LinkCreate(BaseModel):
    original_url: HttpUrl
    custom_alias: str | None = Field(default=None, min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def validate_minute_precision(cls, value: datetime | None) -> datetime | None:
        if value and (value.second != 0 or value.microsecond != 0):
            raise ValueError("expires_at must have minute precision")
        return value


class LinkUpdate(BaseModel):
    original_url: HttpUrl


class LinkRead(BaseModel):
    short_code: str
    short_url: str
    original_url: str
    created_at: datetime
    expires_at: datetime | None
    owner_id: int | None

    model_config = ConfigDict(from_attributes=True)


class LinkStats(BaseModel):
    short_code: str
    original_url: str
    created_at: datetime
    click_count: int
    last_accessed_at: datetime | None
    expires_at: datetime | None


class ExpiredLinkRead(BaseModel):
    short_code: str
    original_url: str
    created_at: datetime
    expired_at: datetime
    click_count: int
    last_accessed_at: datetime | None
    removal_reason: str

    model_config = ConfigDict(from_attributes=True)


class CleanupConfigUpdate(BaseModel):
    days: int = Field(ge=1, le=365)
