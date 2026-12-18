from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class EventCreate(BaseModel):
    name: str = Field(min_length=1)
    wedding_date: date | None = None
    expected_guests: int = Field(default=0, ge=0)


class EventUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    wedding_date: date | None = None
    expected_guests: int | None = Field(default=None, ge=0)


class WeddingEvent(EventCreate):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    status: str = "draft"
    version: int = 1


class EventSummary(BaseModel):
    event_id: str
    version: int
    total_guests: int
    confirmed_guests: int
    pending_guests: int
    declined_guests: int
    table_count: int
    available_seats: int
    warm_seats: int
    wheelchair_spaces: int
