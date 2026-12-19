"""Alias module for the DynamoDB solver Lambda handler."""

from app.solver_lambda_handler import handler, lambda_handler

__all__ = ["handler", "lambda_handler"]
