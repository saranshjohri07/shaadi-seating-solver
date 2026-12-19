# Minimal container-image AWS Lambda smoke test for the Shaadi seating solver.
# Base image: official AWS Lambda Python 3.12 runtime from the public ECR gallery.
FROM public.ecr.aws/lambda/python:3.12

# Install dependencies first so this layer is cached across handler edits.
COPY requirements.txt ${LAMBDA_TASK_ROOT}/requirements.txt
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

# Copy the handler module referenced by CMD below.
COPY handler.py ${LAMBDA_TASK_ROOT}/handler.py

# The Lambda runtime invokes <module>.<function>.
CMD ["handler.lambda_handler"]
