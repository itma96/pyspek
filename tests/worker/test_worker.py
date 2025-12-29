import os
import io
from uuid import uuid4
import wave
import boto3
import pytest
import time
import numpy as np
from pymongo import MongoClient

from pyspek.worker.tasks import process_audio

# MongoDB configuration
MONGODB_USER = os.getenv("MONGODB_USER", "pyspekdev")
MONGODB_PASS = os.getenv("MONGODB_PASS", "dev1234")
MONGODB_HOST = os.getenv("MONGODB_HOST", "10.200.0.238")
MONGODB_PORT = os.getenv("MONGODB_PORT", "27017")
MONGODB_DB = os.getenv("MONGODB_DB", "pyspek-dev")
MONGODB_URI = (
    f"mongodb://{MONGODB_USER}:{MONGODB_PASS}@{MONGODB_HOST}:{MONGODB_PORT}/{MONGODB_DB}"
)

# S3 configuration
S3_ENDPOINT = os.getenv("S3_ENDPOINT", "http://10.200.0.101:9000")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY", "pyspek-dev")
S3_SECRET_KEY = os.getenv(
    "S3_SECRET_KEY", "46e9e31555a03b8ebbeb0b012aed188724e5b933c5fbcccb418bdb20acd35930")
S3_BUCKET = os.getenv("S3_BUCKET", "pyspek-dev")


@pytest.fixture
def mongo_client():
    client = MongoClient(MONGODB_URI)
    yield client
    client.close()


@pytest.fixture
def s3_client():
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET_KEY,
    )


def delete_job_folder(job_id, s3_client):
    # List all objects under the prefix
    response = s3_client.list_objects_v2(Bucket=S3_BUCKET, Prefix=f"{job_id}/")

    objects_to_delete = [{"Key": obj["Key"]} for obj in response["Contents"]]

    # Delete in a single batch
    result = s3_client.delete_objects(
        Bucket=S3_BUCKET,
        Delete={"Objects": objects_to_delete}
    )


def generate_wav_bytes(duration_secs=1, framerate=44100):
    """Generate a 1-second mono 440Hz sine wave WAV file in memory."""
    num_samples = int(duration_secs * framerate)
    buffer = io.BytesIO()

    # Generate sine wave between -1.0 and 1.0
    frequency = 440
    amplitude = 0.5
    t = np.linspace(0, duration_secs, num=num_samples, endpoint=False)
    waveform = amplitude * np.sin(2 * np.pi * frequency * t)

    # Convert to 16-bit PCM and write to WAV
    waveform = (waveform * 32767).astype(np.int16)

    with wave.open(buffer, "wb") as wf:
        wf.setnchannels(1)           # mono
        wf.setsampwidth(2)           # 2 bytes (16-bit audio)
        wf.setframerate(framerate)
        wf.writeframes(waveform.tobytes())

    buffer.seek(0)
    return buffer


def test_process_audio_success(mongo_client, s3_client):
    # Create a test job in MongoDB
    job_id = str(uuid4())
    filename = "test.wav"
    file_hash = "1234567890abcdef"
    s3_key = f"{job_id}/{filename}"

    db = mongo_client[MONGODB_DB]
    jobs = db.get_collection("jobs")
    jobs.insert_one({
        "job_id": job_id,
        "filename": filename,
        "file_hash": file_hash,
        "s3_key": s3_key,
        "status": "QUEUED"
    })

    # Upload a test WAV file to S3
    test_wav = generate_wav_bytes()
    s3_client.upload_fileobj(test_wav, S3_BUCKET, s3_key)

    # Run the actual Celery task
    process_audio(job_id)

    # Verify the job status was updated
    job = jobs.find_one({"job_id": job_id})
    assert job["status"] == "PROCESSED"

    # Check if spectrograms were uploaded
    result = s3_client.list_objects_v2(Bucket=S3_BUCKET, Prefix=f"{job_id}/")
    keys = [obj["Key"] for obj in result.get("Contents", [])]
    assert any("stft.json" in k for k in keys)
    assert any("mfcc.json" in k for k in keys)

    # Clean up db
    jobs.delete_one({"job_id": job_id})

    # Cleanup S3
    delete_job_folder(job_id, s3_client)
