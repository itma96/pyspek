import json
from fastapi.params import Query
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi import APIRouter, Request, HTTPException

from pyspek.api.middleware.middleware import get_correlation_id, get_request_id
from pyspek.api.persistence.minio.service import MinioService
from pyspek.api.persistence.mongodb.jobs import JobRepository
from pyspek.logging.factory import get_logger


router = APIRouter()


@router.get("/features/{job_id}")
async def get_features(
        request: Request,
        job_id: str,
        stft: bool = Query(False),
        mfcc: bool = Query(False)):
    """
    Get audio features for a job.
    """

    request_id = get_request_id()
    correlation_id = get_correlation_id()
    logger = get_logger("pyspek-api", request_id, correlation_id)

    # Validate that exactly one feature is requested
    if not (stft or mfcc):
        logger.error("No feature requested")
        raise HTTPException(
            status_code=400,
            detail="At least one feature must be requested: 'stft' or 'mfcc'."
        )
    if stft and mfcc:
        logger.error("Multiple features requested")
        raise HTTPException(
            status_code=400,
            detail="Only one feature can be requested at a time: 'stft' or 'mfcc'."
        )

    if not hasattr(request.app.state, 'db'):
        logger.error("Database not ready")
        raise HTTPException(status_code=500, detail="Database not ready")

    # Fetch job from MongoDB
    db = request.app.state.db
    job_repo = JobRepository(db)
    job = await job_repo.get_job_by_id(job_id)
    if not job:
        logger.warning(f"Job not found: {job_id}")
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] != "PROCESSED":
        logger.warning(f"Job not processed yet: {job_id}")
        raise HTTPException(status_code=400, detail="Job is not processed yet")

    if not hasattr(request.app.state, 's3_client'):
        logger.error("S3 client not ready")
        raise HTTPException(status_code=500, detail="S3 client not ready")

    # s3_client = request.app.state.s3_client
    minio_service = MinioService()

    # Decide which features to stream
    filename = f"mfcc.json" if mfcc else f"stft.json"

    stream = await minio_service.download_file(job_id, filename)

    # Read all bytes from the generator
    data = b"".join([chunk for chunk in stream])

    # Parse the JSON data
    arr = json.loads(data)

    # Stream back array as NDJSON
    return StreamingResponse(stream_json_array(arr), media_type="application/x-ndjson")


async def stream_json_array(arr):
    """
    Given an array, yield each element as a JSON string, one per yield.
    """

    for x in arr:
        yield (json.dumps(x) + "\n").encode("utf-8")
