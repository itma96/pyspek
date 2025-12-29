import os
import logging
import uvicorn

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo.errors import ConnectionFailure

from pyspek.api.routes import upload, status, features, jobs
from pyspek.api.persistence.mongodb.client import get_db
from pyspek.api.persistence.minio.client import get_s3_client
from pyspek.logging.handlers import TCPLogstashHandler
from pyspek.api.middleware.middleware import RequestContextLogMiddleware

ENV = os.getenv("ENV", "local")

app = FastAPI(title="Pyspek API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    # Allow all origins for development; adjust in production
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(RequestContextLogMiddleware)

app.include_router(upload.router, prefix="/api", tags=["Upload"])
app.include_router(status.router, prefix="/api", tags=["Status"])
app.include_router(features.router, prefix="/api", tags=["Features"])
app.include_router(jobs.router, prefix="/api", tags=["Jobs"])


@app.on_event("startup")
async def startup_event():
    print("Starting...")

    # Initialize database connection
    db_client = get_db()
    try:
        await db_client.command('ping')
    except ConnectionFailure:
        print("Database not available. Exiting...")
        return
    app.state.db = db_client

    # Initialize s3 client
    app.state.s3_client = get_s3_client()


@app.on_event("shutdown")
async def shutdown_event():
    print("Shutting down...")
    # Close database connection if needed
    if hasattr(app.state, 'db'):
        app.state.db.client.close()
    # Close S3 client if needed
    if hasattr(app.state, 's3'):
        app.state.s3.close()

if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
