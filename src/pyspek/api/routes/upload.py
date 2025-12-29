import os

from uuid import uuid4
from datetime import datetime
from fastapi.params import Query
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi import APIRouter, Request, UploadFile, HTTPException, WebSocket, WebSocketDisconnect

from pyspek.api.middleware.middleware import get_correlation_id, get_request_id
from pyspek.api.persistence.minio.service import MinioService
from pyspek.api.persistence.mongodb.jobs import JobRepository
from pyspek.utils.api_utils import compute_file_hash
from pyspek.worker.tasks import process_audio
from pyspek.logging.factory import get_logger

router = APIRouter()

ALLOWED_MIME_TYPES = {"audio/wave"}

# Redis configuration
REDIS_HOST = os.getenv("REDIS_HOST", "redis.dev.proxmox.homelab")
REDIS_PORT = os.getenv("REDIS_PORT", "6379")


@router.post("/upload")
async def upload_file(file: UploadFile, request: Request):
    """
    Upload an audio file to the server.
    Only allows audio files with specific MIME types.
    """
    request_id = get_request_id()
    correlation_id = get_correlation_id()
    logger = get_logger("pyspek-api", request_id, correlation_id)

    if file.content_type not in ALLOWED_MIME_TYPES:
        logger.warning(f"Invalid file type: {file.content_type}")
        raise HTTPException(
            status_code=400, detail=f"Invalid file type. Only {', '.join(sorted(ALLOWED_MIME_TYPES))} are allowed.")

    file_hash = await compute_file_hash(file)

    if not hasattr(request.app.state, 'db'):
        logger.error("Database not ready")
        raise HTTPException(status_code=500, detail="Database not ready")

    db = request.app.state.db
    job_repo = JobRepository(db)

    # Check if job with this hash already exists
    existing = await job_repo.job_exists_by_hash(file_hash)

    if existing and existing['status'] in ["QUEUED", "PROCESSING", "PROCESSED"]:
        logger.warning(f"Job already exists: {existing['job_id']}")
        return JSONResponse(
            status_code=200, content={"job_id": existing["job_id"], "status": "exists", "s3_key": existing["s3_key"]})

    job_id = str(uuid4())

    if not hasattr(request.app.state, 's3_client'):
        logger.error("S3 client not ready")
        raise HTTPException(status_code=500, detail="S3 client not ready")

    # s3_client = request.app.state.s3_client
    minio_service = MinioService()

    # Upload file to MinIO
    logger.info(f"Uploading file {file.filename} to MinIO")
    s3_key = await minio_service.upload_file(
        job_id=job_id,
        file=file.file,
        filename=file.filename,
        content_type=file.content_type
    )

    # Insert job data into MongoDB
    logger.info(f"Inserting job data into MongoDB for job_id: {job_id}")
    job_data = {
        "job_id": job_id,
        "filename": file.filename,
        "file_hash": file_hash,
        "s3_key": s3_key,
        "status": "QUEUED",
        "created_at": datetime.now(),
        "updated_at": None
    }

    await job_repo.insert_job(job_data)

    # trigger celery worker to process the audio
    logger.info(f"Triggering Celery worker for job_id: {job_id}")
    process_audio.delay(job_id, correlation_id)

    return JSONResponse(status_code=200, content={"job_id": job_id, "status": job_data['status'], "s3_key": job_data['s3_key']})
