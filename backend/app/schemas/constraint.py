from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ConstraintType(str, Enum):
    TOGETHER = "together"
    SEPARATE = "separate"


class ConstraintPriority(str, Enum):
    MANDATORY = "mandatory"
    PREFERRED = "preferred"


class ConstraintCreate(BaseModel):
    type: ConstraintType
    guest_ids: list[str] = Field(min_length=2)
    priority: ConstraintPriority
    weight: int = Field(default=1, ge=1, le=100)

    @model_validator(mode="after")
    def check_guest_ids(self):
        if len(set(self.guest_ids)) != len(self.guest_ids):
            raise ValueError("Constraint contains duplicate guest IDs")

        if self.type == ConstraintType.SEPARATE and len(self.guest_ids) != 2:
            raise ValueError("A separation rule requires exactly two guests")
        return self


class ConstraintReplaceItem(ConstraintCreate):
    constraint_id: str | None = None


class Constraint(ConstraintCreate):
    model_config = ConfigDict(from_attributes=True)

    constraint_id: str
    event_id: str
