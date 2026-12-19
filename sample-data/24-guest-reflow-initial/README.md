# 24-guest-reflow-initial

## Description
Initial 24-guest state for reflow

## Files
- `guests.csv` - Guest list for CSV import (headers: name, family_group, rsvp_status, warm_seating, wheelchair_access, preferred_zone)
- `venue.json` - Venue tables for PUT /api/events/{event_id}/venue
- `constraints.json` - Constraints for PUT /api/events/{event_id}/constraints
- `optimization_input.json` - Direct solver input (OptimizationInput)
- `reference_assignments.json` - Known valid seating (if feasible)
- `expected.json` - Expected outcomes and acceptance criteria

## Family Mapping
- **F001** (Family 001): 3 members
- **F002** (Family 002): 2 members
- **F003** (Family 003): 4 members
- **F004** (Family 004): 3 members
- **F005** (Family 005): 3 members

## Statistics
- Total guests: 26
- Confirmed: 26
- Pending: 0
- Declined: 0
- Warm required: 3
- Wheelchair: 0
- Tables: 5 (available: 5)
- Total capacity: 40
- Warm capacity: 24
- Wheelchair spaces: 5
- Mandatory constraints: 6
- Preferred constraints: 0

## Expected Outcomes
```json
{
  "total_guests_initial": 26,
  "total_guests_reflow": 26,
  "confirmed_guests_initial": 24,
  "confirmed_guests_reflow": 24,
  "cancelled_guests": 2,
  "new_guests": 2,
  "expected_moves": 2,
  "expected_retained": 24,
  "expected_stability": 100.0,
  "expected_solver_status": "OPTIMAL"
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
