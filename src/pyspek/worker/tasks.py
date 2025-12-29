import json
import os
import io
import boto3

import redis
import debugpy
import numpy as np
from scipy.io import wavfile
from datetime import datetime
from pymongo import MongoClient
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed

from pyspek.logging.factory import get_logger
from pyspek.worker.celery_app import app
from pyspek.utils.worker_utils import compute_mfcc_frame, compute_mfcc_plot, compute_rms, compute_stft_frame, compute_stft_plot, compute_zero_crossing_rate, split_frames


# Enable debugging
if os.getenv("ENABLE_DEBUGPY", "0") == "1":
    debugpy.listen(("0.0.0.0", 5678))
    print("Waiting for debugger attach...")
    debugpy.wait_for_client()


# MongoDB configuration
MONGODB_USER = os.getenv("MONGODB_USER", "pyspek-dev")
MONGODB_PASS = os.getenv("MONGODB_PASS", "pyspek")
MONGODB_HOST = os.getenv("MONGODB_HOST", "mongodb.dev.proxmox.homelab")
MONGODB_PORT = os.getenv("MONGODB_PORT", "27017")
MONGODB_DB = os.getenv("MONGODB_DB", "pyspek-dev")
MONGODB_URI = (
    f"mongodb://{MONGODB_USER}:{MONGODB_PASS}@{MONGODB_HOST}:{MONGODB_PORT}/{MONGODB_DB}"
)

# S3 configuration
S3_ENDPOINT = os.getenv("S3_ENDPOINT", "http://minio.dev.proxmox.homelab:9000")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY", "pyspek-dev")
S3_SECRET_KEY = os.getenv(
    "S3_SECRET_KEY", "46e9e31555a03b8ebbeb0b012aed188724e5b933c5fbcccb418bdb20acd35930")

S3_BUCKET = os.getenv("S3_BUCKET", "pyspek-dev")

# Redis configuration
REDIS_HOST = os.getenv("REDIS_URL", "redis://redis.dev.proxmox.homelab:6379/0")


@app.task(name="pyspek.process_audio")
def process_audio(job_id: str, correlation_id: str = None):
    logger = get_logger("pyspek-celery-worker", correlation_id=correlation_id)
    logger.info(f"Processing job: {job_id}")
    # TODO: download from MinIO, extract features, update Mongo
    try:
        db_client = MongoClient(MONGODB_URI)
        db = db_client[MONGODB_DB]
        jobs = db.get_collection("jobs")
        job = jobs.find_one({"job_id": job_id})
        if not job:
            logger.warning(f"Job {job_id} not found.")
            return
        filename = job["filename"]
        file_hash = job["file_hash"]
        s3_key = job["s3_key"]
        status = job["status"]
        if status != "QUEUED":
            logger.warning(f"Job {job_id} is not in state QUEUED. Aborting...")
            return
        logger.info(
            f"Processing file: {filename}, hash: {file_hash}, S3 key: {s3_key}")

        # Update job status to PROCESSING
        jobs.update_one({"job_id": job_id}, {"$set": {"status": "PROCESSING"}})

        # Send update to Redis
        redis_client = redis.Redis.from_url(REDIS_HOST)
        message = {
            "status": "PROCESSING",
            "message": "Processing started",
            "percentage": 0,
        }
        redis_client.publish(f"process_audio:{job_id}", json.dumps(message))

        message = {
            "status": "PROCESSING",
            "message": "Downloading file from S3",
            "percentage": 0,
        }
        redis_client.publish(f"process_audio:{job_id}", json.dumps(message))

        s3_client = boto3.client(
            "s3",
            endpoint_url=S3_ENDPOINT,
            aws_access_key_id=S3_ACCESS_KEY,
            aws_secret_access_key=S3_SECRET_KEY,
        )
        # Download file from S3
        buffer = io.BytesIO()
        s3_client.download_fileobj(
            Bucket=S3_BUCKET, Key=s3_key, Fileobj=buffer)

        buffer.seek(0)

        sample_rate, audio = wavfile.read(buffer)

        # If stereo, take only left channel
        if audio.ndim > 1:
            audio = audio[:, 0]

        # Normalize audio to float32 in range [-1.0, 1.0]
        if np.issubdtype(audio.dtype, np.integer):
            audio = audio.astype(np.float32) / np.iinfo(audio.dtype).max

        message = {
            "status": "PROCESSING",
            "message": "Computing ZCR & RMS",
            "percentage": 30,
        }
        redis_client.publish(f"process_audio:{job_id}", json.dumps(message))

        zcr = compute_zero_crossing_rate(audio)
        logger.info(f"Zero Crossing Rate (ZCR): {zcr}")

        rms = compute_rms(audio)
        logger.info(f"Root Mean Square (RMS): {rms}")

        frames = split_frames(audio, sample_rate=sample_rate,
                              frame_size=1024, hop_size=512)

        message = {
            "status": "PROCESSING",
            "message": "Computing features",
            "percentage": 40,
        }
        redis_client.publish(f"process_audio:{job_id}", json.dumps(message))

        stft_frames = []
        mfcc_frames = []

        with ThreadPoolExecutor() as pool:
            # Submit STFT jobs
            stft_futures = [
                pool.submit(compute_stft_frame, frame)
                for frame in frames
            ]

            # Submit MFCC jobs as soon as each STFT result is available
            mfcc_futures = [
                pool.submit(compute_mfcc_frame, future.result())
                for future in as_completed(stft_futures)
                # collect STFT result as a side effect
                if not stft_frames.append(future.result())
            ]

            mfcc_frames = [future.result()
                           for future in as_completed(mfcc_futures)
                           ]

        # Sort frames by timestamp
        stft_frames.sort(key=lambda f: f.ts)
        mfcc_frames.sort(key=lambda f: f.ts)

        # Create a 2D numpy array from the data fields of sorted stft_frames
        stft_matrix = np.stack([frame.data for frame in stft_frames], axis=0)

        # Create a 2D numpy array from the data fields of sorted mfcc_frames
        mfcc_matrix = np.stack([frame.data for frame in mfcc_frames], axis=0)

        message = {
            "status": "PROCESSING",
            "message": "Saving results to S3",
            "percentage": 65,
        }
        redis_client.publish(f"process_audio:{job_id}", json.dumps(message))

        # Save matrices as json files to minio
        s3_client.put_object(
            Bucket=S3_BUCKET,
            Key=f"{job_id}/stft.json",
            Body=json.dumps(stft_matrix.tolist()).encode('utf-8'),
            ContentType='application/json'
        )
        s3_client.put_object(
            Bucket=S3_BUCKET,
            Key=f"{job_id}/mfcc.json",
            Body=json.dumps(mfcc_matrix.tolist()).encode('utf-8'),
            ContentType='application/json'
        )

        message = {
            "status": "PROCESSING",
            "message": "Generating plots",
            "percentage": 75,
        }
        redis_client.publish(f"process_audio:{job_id}", json.dumps(message))

        # Generate plots
        stft_plot_buf = compute_stft_plot(stft_matrix, sample_rate=sample_rate)
        mfcc_plot_buf = compute_mfcc_plot(mfcc_matrix, sample_rate=sample_rate)

        # Upload plots to S3
        s3_client.put_object(
            Bucket=S3_BUCKET,
            Key=f"{job_id}/stft_plot.png",
            Body=stft_plot_buf.getvalue(),
            ContentType='image/png'
        )

        s3_client.put_object(
            Bucket=S3_BUCKET,
            Key=f"{job_id}/mfcc_plot.png",
            Body=mfcc_plot_buf.getvalue(),
            ContentType='image/png'
        )

        # Update job status to PROCESSED
        jobs.update_one({"job_id": job_id}, {
            "$set": {
                "status": "PROCESSED",
                "updated_at": datetime.now()
            }
        })

        message = {
            "status": "PROCESSED",
            "message": "Done!",
            "percentage": 100,
        }
        redis_client.publish(f"process_audio:{job_id}", json.dumps(message))

    except Exception as e:
        logger.error(f"Error processing job {job_id}: {e}")
        # Update job status to FAILED
        jobs.update_one({"job_id": job_id}, {
            "$set": {
                "status": "FAILED",
                "updated_at": datetime.now()
            }
        })
        message = {
            "status": "FAILED",
            "message": str(e),
        }
        redis_client.publish(f"process_audio:{job_id}", json.dumps(message))
    finally:
        db_client.close()

    logger.info(f"Processing job: {job_id} completed.")
