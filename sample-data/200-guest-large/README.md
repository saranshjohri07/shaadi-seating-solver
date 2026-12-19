# 200-guest-large

## Description
Large wedding with 200 guests, 20 families

## Files
- `guests.csv` - Guest list for CSV import (headers: name, family_group, rsvp_status, warm_seating, wheelchair_access, preferred_zone)
- `venue.json` - Venue tables for PUT /api/events/{event_id}/venue
- `constraints.json` - Constraints for PUT /api/events/{event_id}/constraints
- `optimization_input.json` - Direct solver input (OptimizationInput)
- `reference_assignments.json` - Known valid seating (if feasible)
- `expected.json` - Expected outcomes and acceptance criteria

## Family Mapping
- **F001** (Family 001): 6 members
- **F002** (Family 002): 8 members
- **F003** (Family 003): 7 members
- **F004** (Family 004): 1 members
- **F005** (Family 005): 7 members
- **F006** (Family 006): 8 members
- **F007** (Family 007): 1 members
- **F008** (Family 008): 8 members
- **F009** (Family 009): 8 members
- **F010** (Family 010): 7 members
- **F011** (Family 011): 6 members
- **F012** (Family 012): 8 members
- **F013** (Family 013): 1 members
- **F014** (Family 014): 6 members
- **F015** (Family 015): 5 members
- **F016** (Family 016): 8 members
- **F017** (Family 017): 6 members
- **F018** (Family 018): 8 members
- **F019** (Family 019): 1 members
- **F020** (Family 020): 90 members

## Statistics
- Total guests: 200
- Confirmed: 180
- Pending: 12
- Declined: 8
- Warm required: 20
- Wheelchair: 8
- Tables: 32 (available: 32)
- Total capacity: 292
- Warm capacity: 90
- Wheelchair spaces: 34
- Mandatory constraints: 25
- Preferred constraints: 25

## Expected Outcomes
```json
{
  "total_guests": 200,
  "confirmed_guests": 180,
  "pending_guests": 12,
  "declined_guests": 8,
  "total_tables": 32,
  "available_tables": 32,
  "total_capacity": 292,
  "warm_capacity": 90,
  "wheelchair_spaces": 34,
  "mandatory_constraints": 25,
  "preferred_constraints": 25,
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
