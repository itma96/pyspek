from datetime import datetime
from fastapi.responses import JSONResponse
from fastapi import APIRouter, Request, HTTPException

from pyspek.api.middleware.middleware import get_correlation_id, get_request_id
from pyspek.api.persistence.mongodb.jobs import JobRepository
from pyspek.logging.factory import get_logger

router = APIRouter()


@router.get("/jobs")
async def get_jobs(request: Request):
    """
    Get a list of all jobs.
    """

    request_id = get_request_id()
    correlation_id = get_correlation_id()
    logger = get_logger("pyspek-api", request_id, correlation_id)

    logger.info("Fetching all jobs")

    if not hasattr(request.app.state, 'db'):
        logger.error("Database not ready")
        raise HTTPException(status_code=500, detail="Database not ready")

    db = request.app.state.db
    job_repo = JobRepository(db)

    jobs = await job_repo.get_all()
    for job in jobs:
        job.pop("_id", None)  # Remove MongoDB internal ID
        job["created_at"] = job["created_at"].strftime("%d-%m-%Y %H:%M:%S")
        job["updated_at"] = job["updated_at"].strftime("%d-%m-%Y %H:%M:%S")

    return JSONResponse(status_code=200, content=jobs)


@router.get("/jobs/{job_id}")
async def get_job(request: Request, job_id: str):
    """
    Get details of a specific job by job_id.
    """

    request_id = get_request_id()
    correlation_id = get_correlation_id()
    logger = get_logger("pyspek-api", request_id, correlation_id)

    logger.info(f"Fetching job with ID: {job_id}")

    if not hasattr(request.app.state, 'db'):
        logger.error("Database not ready")
        raise HTTPException(status_code=500, detail="Database not ready")

    db = request.app.state.db
    job_repo = JobRepository(db)

    job = await job_repo.get_job_by_id(job_id)
    if not job:
        logger.warning(f"Job with ID {job_id} not found")
        raise HTTPException(status_code=404, detail="Job not found")

    job.pop("_id", None)  # Remove MongoDB internal ID
    job["created_at"] = job["created_at"].strftime("%d-%m-%Y %H:%M:%S")
    job["updated_at"] = job["updated_at"].strftime("%d-%m-%Y %H:%M:%S")

    return JSONResponse(status_code=200, content=job)
