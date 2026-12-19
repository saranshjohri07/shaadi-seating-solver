# 04-guest-small

## Description
Existing 4-guest fixture from small_wedding.json

## Files
- `guests.csv` - Guest list for CSV import (headers: name, family_group, rsvp_status, warm_seating, wheelchair_access, preferred_zone)
- `venue.json` - Venue tables for PUT /api/events/{event_id}/venue
- `constraints.json` - Constraints for PUT /api/events/{event_id}/constraints
- `optimization_input.json` - Direct solver input (OptimizationInput)
- `reference_assignments.json` - Known valid seating (if feasible)
- `expected.json` - Expected outcomes and acceptance criteria

## Family Mapping
- **F001** (Family 001): 2 members

## Statistics
- Total guests: 4
- Confirmed: 4
- Pending: 0
- Declined: 0
- Warm required: 1
- Wheelchair: 1
- Tables: 2 (available: 2)
- Total capacity: 4
- Warm capacity: 2
- Wheelchair spaces: 1
- Mandatory constraints: 2
- Preferred constraints: 0

## Expected Outcomes
```json
{
  "total_guests": 4,
  "confirmed_guests": 4,
  "pending_guests": 0,
  "declined_guests": 0,
  "total_tables": 2,
  "available_tables": 2,
  "total_capacity": 4,
  "warm_capacity": 2,
  "wheelchair_spaces": 1,
  "mandatory_constraints": 2,
  "preferred_constraints": 0,
  "expected_solver_status": "OPTIMAL",
  "expected_preference_score": 100.0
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
