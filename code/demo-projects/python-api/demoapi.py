import os

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/")
def index():
    return {"service": "python-api", "environment": os.getenv("APP_ENV", "local")}


@app.get("/healthz", response_class=PlainTextResponse)
@app.get("/readyz", response_class=PlainTextResponse)
def probe():
    return "ok"


@app.get("/version", response_class=PlainTextResponse)
def version():
    return os.getenv("APP_REVISION", "local")
