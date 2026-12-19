# Solver Lambda v2: runs the full DynamoDB-backed solver handler.
# Build context is the backend/ directory:
#   docker build -f infra/solver_lambda_v2/Dockerfile -t <image> backend

FROM public.ecr.aws/lambda/python:3.13

# Pinned dependencies, including boto3 for DynamoDB access.
COPY requirements-lambda.txt requirements-solver-lambda.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements-solver-lambda.txt

# Application code, schemas, solver modules and DynamoDB repositories.
COPY app/ ${LAMBDA_TASK_ROOT}/app/

# Lambda entry point: backend/app/solver_lambda_handler.py
CMD ["app.solver_lambda_handler.lambda_handler"]
