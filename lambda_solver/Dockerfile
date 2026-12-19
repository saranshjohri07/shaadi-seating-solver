FROM public.ecr.aws/lambda/python:3.12
RUN pip install --no-cache-dir ortools
COPY lambda_handler.py ${LAMBDA_TASK_ROOT}/
CMD ["lambda_handler.handler"]