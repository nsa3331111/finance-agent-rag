"""AWS Lambda entry point (behind a Function URL or API Gateway)."""

from mangum import Mangum

from .api import app

handler = Mangum(app, lifespan="off")
