import os
import asyncio
import json
import redis.asyncio as aioredis

from time import time
from fastapi.responses import JSONResponse
from fastapi import APIRouter, Request, HTTPException, WebSocket, WebSocketDisconnect

from pyspek.api.middleware.middleware import get_correlation_id, get_request_id
from pyspek.api.persistence.mongodb.jobs import JobRepository
from pyspek.logging.factory import get_logger

# Redis configuration
REDIS_HOST = os.getenv("REDIS_HOST", "redis.dev.proxmox.homelab")
REDIS_PORT = os.getenv("REDIS_PORT", "6379")

router = APIRouter()


@router.get("/status/{job_id}")
async def get_job_status(job_id: str, request: Request):
    """
    Get the status of a job by its ID.
    """

    request_id = get_request_id()
    correlation_id = get_correlation_id()
    logger = get_logger("pyspek-api", request_id, correlation_id)

    logger.info(f"Fetching status for job_id: {job_id}")

    if not hasattr(request.app.state, 'db'):
        logger.error("Database not ready")
        raise HTTPException(status_code=500, detail="Database not ready")

    db = request.app.state.db
    job_repo = JobRepository(db)

    job = await job_repo.get_job_by_id(job_id)
    if not job:
        logger.warning(f"Job not found: {job_id}")
        raise HTTPException(status_code=404, detail="Job not found")

    return JSONResponse(status_code=200, content={
        "status": job["status"],
    })


@router.websocket("/ws/status/{job_id}")
async def get_job_status_ws(websocket: WebSocket, job_id: str):
    """
    WebSocket endpoint to get real-time job status updates.
    """
    await websocket.accept()

    request_id = get_request_id()
    correlation_id = get_correlation_id()
    logger = get_logger("pyspek-api", request_id, correlation_id)

    pubsub = None

    try:
        db = websocket.app.state.db
        job_repo = JobRepository(db)

        job = await job_repo.get_job_by_id(job_id)
        if not job:
            logger.warning(f"Job not found: {job_id}")
            await websocket.send_json({"error": "Job not found"})
            await websocket.close()

        status = job["status"]

        if status in ["PROCESSED", "FAILED"]:
            await websocket.send_json({"status": status, "message": ""})
            return

        if status == "QUEUED":
            timeout = time() + 60 * 10  # 10 minutes timeout
            # Wait for celery worker to pick up the job and start processing
            while status == "QUEUED":
                await websocket.send_json({"status": "QUEUED", "message": "Job is queued"})
                job = await job_repo.get_job_by_id(job_id)
                status = job["status"]
                if status != "QUEUED":
                    break
                if time() > timeout:
                    await websocket.send_json({"status": "UNKNOWN", "message": "Timeout!"})
                    return

                await asyncio.sleep(1)

        redis = aioredis.Redis(host=REDIS_HOST, port=REDIS_PORT)
        pubsub = redis.pubsub()
        await pubsub.subscribe(f"process_audio_{job_id}")

        timeout = time() + 60 * 10  # 10 minutes timeout
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1)
            if message and message["type"] == "message":
                payload = json.loads(message["data"])
                await websocket.send_json(payload)
                if payload["status"] in ["PROCESSED", "FAILED"]:
                    return
            if time() > timeout:
                await websocket.send_json({"status": "UNKNOWN", "message": "Timeout!"})
                return

            await asyncio.sleep(1)

    except (asyncio.TimeoutError, asyncio.CancelledError, WebSocketDisconnect) as e:
        logger.error(f"WebSocket connection closed: {e}")
    except Exception as e:
        # This is unexpected :D
        logger.error(f"Unexpected error: {e}")
    finally:
        if pubsub:
            await pubsub.unsubscribe(f"process_audio_{job_id}")
            await pubsub.close()
        await websocket.close()
