from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)

from app.core.database import Base


def generate_id():
    return str(uuid4())


class WeddingEvent(Base):
    __tablename__ = "events"

    event_id = Column(String, primary_key=True, default=generate_id)
    name = Column(String, nullable=False)
    wedding_date = Column(Date, nullable=True)
    expected_guests = Column(Integer, default=0, nullable=False)
    status = Column(String, default="draft", nullable=False)
    version = Column(Integer, default=1, nullable=False)


class FamilyGroup(Base):
    __tablename__ = "families"

    family_group_id = Column(String, primary_key=True, default=generate_id)
    event_id = Column(String, ForeignKey("events.event_id"), nullable=False, index=True)
    name = Column(String, nullable=False)


class Guest(Base):
    __tablename__ = "guests"

    guest_id = Column(String, primary_key=True, default=generate_id)
    event_id = Column(String, ForeignKey("events.event_id"), nullable=False, index=True)
    name = Column(String, nullable=False)

    family_group_id = Column(
        String, ForeignKey("families.family_group_id"), nullable=True
    )

    rsvp_status = Column(String, default="pending", nullable=False)

    requirements = Column(JSON, default=dict, nullable=False)
    preferences = Column(JSON, default=dict, nullable=False)


class VenueTable(Base):
    __tablename__ = "venue_tables"

    table_id = Column(String, primary_key=True, default=generate_id)
    event_id = Column(String, ForeignKey("events.event_id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    capacity = Column(Integer, nullable=False)
    zone = Column(String, default="normal", nullable=False)

    wheelchair_spaces = Column(Integer, default=0, nullable=False)

    position = Column(JSON, default=dict, nullable=False)
    available = Column(Boolean, default=True, nullable=False)

    __table_args__ = (
        CheckConstraint("capacity > 0"),
        CheckConstraint("wheelchair_spaces >= 0"),
        CheckConstraint("wheelchair_spaces <= capacity"),
    )


class Constraint(Base):
    __tablename__ = "constraints"

    constraint_id = Column(String, primary_key=True, default=generate_id)
    event_id = Column(String, ForeignKey("events.event_id"), nullable=False, index=True)

    type = Column(String, nullable=False)
    guest_ids = Column(JSON, nullable=False)
    priority = Column(String, nullable=False)
    weight = Column(Integer, default=1, nullable=False)


class SeatingPlan(Base):
    __tablename__ = "seating_plans"

    plan_id = Column(String, primary_key=True, default=generate_id)
    event_id = Column(String, ForeignKey("events.event_id"), nullable=False, index=True)
    input_version = Column(Integer, nullable=False)
    status = Column(String, default="draft", nullable=False)

    solver_status = Column(String, nullable=False)
    preference_score = Column(Float, nullable=True)
    validation_report = Column(JSON, default=dict, nullable=False)

    input_snapshot = Column(JSON, nullable=False)
    finalized_at = Column(DateTime, nullable=True)


class SeatingAssignment(Base):
    __tablename__ = "seating_assignments"

    plan_id = Column(String, ForeignKey("seating_plans.plan_id"), primary_key=True)
    guest_id = Column(String, primary_key=True)
    table_id = Column(String, nullable=False)
    locked = Column(Boolean, default=False, nullable=False)


class OptimizationJob(Base):
    __tablename__ = "optimization_jobs"

    job_id = Column(String, primary_key=True, default=generate_id)
    event_id = Column(String, ForeignKey("events.event_id"), nullable=False, index=True)
    input_version = Column(Integer, nullable=False)
    mode = Column(String, default="generate", nullable=False)
    status = Column(String, default="queued", nullable=False)
    request_payload = Column(JSON, nullable=False)

    plan_id = Column(String, ForeignKey("seating_plans.plan_id"), nullable=True)
    error = Column(Text, nullable=True)
