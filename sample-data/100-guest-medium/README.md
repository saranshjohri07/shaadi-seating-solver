# 100-guest-medium

## Description
Medium wedding with 100 guests, 12 families

## Files
- `guests.csv` - Guest list for CSV import (headers: name, family_group, rsvp_status, warm_seating, wheelchair_access, preferred_zone)
- `venue.json` - Venue tables for PUT /api/events/{event_id}/venue
- `constraints.json` - Constraints for PUT /api/events/{event_id}/constraints
- `optimization_input.json` - Direct solver input (OptimizationInput)
- `reference_assignments.json` - Known valid seating (if feasible)
- `expected.json` - Expected outcomes and acceptance criteria

## Family Mapping
- **F001** (Family 001): 4 members
- **F002** (Family 002): 7 members
- **F003** (Family 003): 8 members
- **F004** (Family 004): 5 members
- **F005** (Family 005): 4 members
- **F006** (Family 006): 2 members
- **F007** (Family 007): 5 members
- **F008** (Family 008): 8 members
- **F009** (Family 009): 8 members
- **F010** (Family 010): 1 members
- **F011** (Family 011): 1 members
- **F012** (Family 012): 47 members

## Statistics
- Total guests: 100
- Confirmed: 90
- Pending: 5
- Declined: 5
- Warm required: 12
- Wheelchair: 5
- Tables: 12 (available: 12)
- Total capacity: 112
- Warm capacity: 40
- Wheelchair spaces: 16
- Mandatory constraints: 14
- Preferred constraints: 14

## Expected Outcomes
```json
{
  "total_guests": 100,
  "confirmed_guests": 90,
  "pending_guests": 5,
  "declined_guests": 5,
  "total_tables": 12,
  "available_tables": 12,
  "total_capacity": 112,
  "warm_capacity": 40,
  "wheelchair_spaces": 16,
  "mandatory_constraints": 14,
  "preferred_constraints": 14,
  "expected_solver_status": "OPTIMAL",
  "expected_preference_score": null
}
```

## Usage
### Direct Solver Benchmark
```python
from app.schemas.seating import OptimizationInput
from app.solver.optimizer import optimize_seating, default_options

with open("optimization_input.json") as f:
    data = OptimizationInput.model_validate_json(f.read())

result = optimize_seating(data, default_options())
print(result.solver_status, result.preference_score)
```

### API End-to-End Test
```bash
# 1. Create event
curl -X POST http://localhost:8000/api/events -H "Content-Type: application/json" -d '{"name": "Test Wedding"}'

# 2. Import guests
curl -X POST http://localhost:8000/api/events/{event_id}/guests/import -F "file=@guests.csv"

# 3. Set venue
curl -X PUT http://localhost:8000/api/events/{event_id}/venue -H "Content-Type: application/json" -d @venue.json

# 4. Set constraints
curl -X PUT http://localhost:8000/api/events/{event_id}/constraints -H "Content-Type: application/json" -d @constraints.json

# 5. Validate
curl -X POST http://localhost:8000/api/events/{event_id}/validate

# 6. Generate seating
curl -X POST http://localhost:8000/api/events/{event_id}/optimization-jobs -H "Content-Type: application/json" -d '{"mode": "generate", "event_version": 1}'

# 7. Poll job, get plan, finalize, export
```
