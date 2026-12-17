from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class EventCreate(BaseModel):
    name: str = Field(min_length=1)
    wedding_date: date | None = None
    expected_guests: int = Field(default=0, ge=0)


class WeddingEvent(EventCreate):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    status: str = "draft"
    version: int = 1
