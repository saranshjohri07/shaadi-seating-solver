# 400-guest-grand

## Description
Grand wedding with 400 guests, 44 tables (12 warm, 26 normal, 6 draught)

## Files
- `guests.csv` - Guest list for CSV import (headers: name, family_group, rsvp_status, warm_seating, wheelchair_access, preferred_zone)
- `venue.json` - Venue tables for PUT /api/events/{event_id}/venue
- `constraints.json` - Constraints for PUT /api/events/{event_id}/constraints
- `optimization_input.json` - Direct solver input (OptimizationInput)
- `reference_assignments.json` - Known valid seating (if feasible)
- `expected.json` - Expected outcomes and acceptance criteria

## Family Mapping
- **F001** (Family 001): 1 members
- **F002** (Family 002): 4 members
- **F003** (Family 003): 1 members
- **F004** (Family 004): 10 members
- **F005** (Family 005): 4 members
- **F006** (Family 006): 5 members
- **F007** (Family 007): 3 members
- **F008** (Family 008): 5 members
- **F009** (Family 009): 1 members
- **F010** (Family 010): 10 members
- **F011** (Family 011): 10 members
- **F012** (Family 012): 10 members
- **F013** (Family 013): 9 members
- **F014** (Family 014): 2 members
- **F015** (Family 015): 5 members
- **F016** (Family 016): 1 members
- **F017** (Family 017): 4 members
- **F018** (Family 018): 7 members
- **F019** (Family 019): 1 members
- **F020** (Family 020): 6 members
- **F021** (Family 021): 6 members
- **F022** (Family 022): 7 members
- **F023** (Family 023): 1 members
- **F024** (Family 024): 3 members
- **F025** (Family 025): 3 members
- **F026** (Family 026): 10 members
- **F027** (Family 027): 10 members
- **F028** (Family 028): 2 members
- **F029** (Family 029): 1 members
- **F030** (Family 030): 4 members
- **F031** (Family 031): 10 members
- **F032** (Family 032): 4 members
- **F033** (Family 033): 10 members
- **F034** (Family 034): 10 members
- **F035** (Family 035): 220 members

## Statistics
- Total guests: 400
- Confirmed: 400
- Pending: 0
- Declined: 0
- Warm required: 30
- Wheelchair: 15
- Tables: 44 (available: 44)
- Total capacity: 440
- Warm capacity: 120
- Wheelchair spaces: 36
- Mandatory constraints: 45
- Preferred constraints: 50

## Expected Outcomes
```json
{
  "total_guests": 400,
  "confirmed_guests": 400,
  "pending_guests": 0,
  "declined_guests": 0,
  "total_tables": 44,
  "available_tables": 44,
  "total_capacity": 440,
  "warm_capacity": 120,
  "wheelchair_spaces": 36,
  "mandatory_constraints": 45,
  "preferred_constraints": 50,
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
