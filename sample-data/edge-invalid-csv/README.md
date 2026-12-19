# edge-invalid-csv

## Description
CSV import validation test data

## Files
- `guests.csv` - Guest list for CSV import (headers: name, family_group, rsvp_status, warm_seating, wheelchair_access, preferred_zone)
- `venue.json` - Venue tables for PUT /api/events/{event_id}/venue
- `constraints.json` - Constraints for PUT /api/events/{event_id}/constraints
- `optimization_input.json` - Direct solver input (OptimizationInput)
- `reference_assignments.json` - Known valid seating (if feasible)
- `expected.json` - Expected outcomes and acceptance criteria

## Family Mapping

## Statistics
- Total guests: 1
- Confirmed: 1
- Pending: 0
- Declined: 0
- Warm required: 0
- Wheelchair: 0
- Tables: 1 (available: 1)
- Total capacity: 4
- Warm capacity: 0
- Wheelchair spaces: 0
- Mandatory constraints: 0
- Preferred constraints: 0

## Expected Outcomes
```json
{
  "test_type": "csv_import_validation",
  "invalid_rows": [
    {
      "name": "",
      "error": "Name is required"
    },
    {
      "name": "Invalid RSVP",
      "rsvp_status": "invalid",
      "error": "Invalid RSVP status"
    },
    {
      "name": "Invalid Warm",
      "warm_seating": "invalid",
      "error": "Invalid warm_seating"
    },
    {
      "name": "Invalid Wheelchair",
      "wheelchair_access": "invalid",
      "error": "Invalid wheelchair_access"
    },
    {
      "name": "Invalid Zone",
      "preferred_zone": "invalid",
      "error": "Invalid preferred_zone"
    }
  ]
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
