# Shaadi Seating Solver

## Stack
- Python 3.13
- FastAPI
- SQLite
- SQLAlchemy
- Pydantic
- OR-Tools CP-SAT
- Docker Compose

## Local Setup

1. Clone the repository.
2. Copy .env.example to .env.
3. Run docker compose up --build -d.
4. Open http://localhost:8000/docs.

## Health Check
GET /api/health

## Testing
docker compose run --rm -e DATABASE_URL=sqlite:////tmp/test.db backend python -m pytest -q

## Development Rules
- Create feature branches from main.
- Do not commit .env or local database files.
- Coordinate changes to shared schemas and dependencies.
- Use pull requests for integration.
- Keep solver logic independent of HTTP and database layers.

## Ownership
Developer 1: Wedding, guests, families and venue.
Developer 2: Constraints, optimization, validation and reflow.
Shared: Contracts, integration, frontend and AWS deployment.
