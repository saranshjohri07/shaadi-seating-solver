from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class RSVPStatus(str, Enum):
    CONFIRMED = "confirmed"
    PENDING = "pending"
    DECLINED = "declined"


class WarmRequirement(str, Enum):
    NONE = "none"
    REQUIRED = "required"


class Zone(str, Enum):
    WARM = "warm"
    NORMAL = "normal"
    DRAUGHT = "draught"


class GuestRequirements(BaseModel):
    warm_seating: WarmRequirement = WarmRequirement.NONE
    wheelchair_access: bool = False


class GuestPreferences(BaseModel):
    preferred_zone: Zone | None = None


class FamilyGroup(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    family_group_id: str
    event_id: str
    name: str = Field(min_length=1)


class FamilyGroupCreate(BaseModel):
    name: str = Field(min_length=1)


class GuestCreate(BaseModel):
    name: str = Field(min_length=1)
    family_group_id: str | None = None
    rsvp_status: RSVPStatus = RSVPStatus.PENDING

    requirements: GuestRequirements = Field(default_factory=GuestRequirements)
    preferences: GuestPreferences = Field(default_factory=GuestPreferences)


class GuestUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    family_group_id: str | None = None
    rsvp_status: RSVPStatus | None = None
    requirements: GuestRequirements | None = None
    preferences: GuestPreferences | None = None


class Guest(GuestCreate):
    model_config = ConfigDict(from_attributes=True)

    guest_id: str
    event_id: str


class GuestImportError(BaseModel):
    row: int
    field: str
    message: str


class GuestImportResult(BaseModel):
    imported_count: int
    errors: list[GuestImportError] = Field(default_factory=list)
    event_version: int
