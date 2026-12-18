from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.guest import Zone


class Position(BaseModel):
    x: float = 0
    y: float = 0


class VenueTableCreate(BaseModel):
    name: str = Field(min_length=1)
    capacity: int = Field(gt=0)
    zone: Zone = Zone.NORMAL

    wheelchair_spaces: int = Field(default=0, ge=0)
    position: Position = Field(default_factory=Position)
    available: bool = True

    @model_validator(mode="after")
    def check_wheelchair_capacity(self):
        if self.wheelchair_spaces > self.capacity:
            raise ValueError("Wheelchair spaces cannot exceed table capacity")

        return self


class VenueTableReplace(VenueTableCreate):
    """Table definition for venue replacement; optional table_id to preserve existing IDs."""
    table_id: str | None = None


class VenueTable(VenueTableCreate):
    model_config = ConfigDict(from_attributes=True)

    table_id: str
    event_id: str
