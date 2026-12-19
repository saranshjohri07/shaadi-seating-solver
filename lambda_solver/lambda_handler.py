from ortools.sat.python import cp_model

def handler(event, context):
    n_guests = int(event.get("guests", 4))
    n_tables = 2
    model = cp_model.CpModel()
    x = {(g, t): model.NewBoolVar(f"x_{g}_{t}")
         for g in range(n_guests) for t in range(n_tables)}
    for g in range(n_guests):
        model.AddExactlyOne(x[g, t] for t in range(n_tables))
    for t in range(n_tables):
        model.Add(sum(x[g, t] for g in range(n_guests)) <= (n_guests + 1) // 2)
    solver = cp_model.CpSolver()
    status = solver.Solve(model)
    seats = {g: t for g in range(n_guests) for t in range(n_tables)
             if solver.Value(x[g, t])}
    return {"status": solver.StatusName(status), "assignments": seats}