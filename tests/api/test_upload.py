import json
import os
import io
import random
import wave
import boto3
import pytest
import time
import numpy as np
from uuid import uuid4
from pymongo import MongoClient
from fastapi.testclient import TestClient

from pyspek.api.main import app
import redis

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

# Redis configuration
REDIS_HOST = os.getenv("REDIS_URL", "redis://10.200.0.76:6379/0")


@pytest.fixture(scope="session")
def mongo_client():
    client = MongoClient(MONGODB_URI)
    yield client
    client.close()


@pytest.fixture(scope="session")
def s3_client():
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET_KEY,
    )


@pytest.fixture(scope="session")
def redis_client():
    return redis.Redis.from_url(REDIS_HOST)


@pytest.fixture(scope="session")
def app_client():
    """
    Create a test client for the FastAPI app.
    """
    with TestClient(app) as client:
        yield client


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


def test_upload_audio_success(app_client, mongo_client, s3_client):
    wav_bytes = generate_wav_bytes()

    files = {
        "file": ("test.wav", wav_bytes, "audio/wave"),
    }

    response = app_client.post("/api/upload", files=files)

    assert response.status_code == 200
    data = response.json()
    job_id = data.get("job_id")
    s3_key = data.get("s3_key")

    assert job_id is not None
    assert s3_key is not None

    # Wait for job to be processed
    time.sleep(10)

    # Assert job was inserted in Mongo
    db = mongo_client[MONGODB_DB]
    jobs = db.get_collection("jobs")
    job = jobs.find_one({"job_id": job_id})

    assert job is not None
    assert job["filename"] == "test.wav"
    assert job["status"] == "PROCESSED"

    # Verify file exists in S3
    response = s3_client.head_object(Bucket=S3_BUCKET, Key=s3_key)
    assert response["ResponseMetadata"]["HTTPStatusCode"] == 200
    assert response["ContentType"] == "audio/wave"

    # Clean up db
    jobs.delete_one({"job_id": job_id})

    # Cleanup S3
    delete_job_folder(job_id, s3_client)


def test_upload_audio_invalid_type(app_client):
    files = {
        "file": ("test.txt", io.BytesIO(b"hello world"), "text/plain"),
    }

    response = app_client.post("/api/upload", files=files)

    assert response.status_code == 400
    assert "Invalid file type" in response.json()["detail"]


def test_get_status_success(app_client, mongo_client):
    # Create a test job in MongoDB
    job_id = str(uuid4())
    db = mongo_client[MONGODB_DB]
    jobs = db.get_collection("jobs")
    jobs.insert_one({
        "job_id": job_id,
        "filename": "test.wav",
        "file_hash": "1234567890abcdef",
        "s3_key": f"{job_id}/test.wav",
        "status": "QUEUED"
    })

    response = app_client.get(f"/api/status/{job_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "QUEUED"

    # Update job status to PRCESSED
    jobs.update_one({"job_id": job_id}, {"$set": {"status": "PROCESSED"}})

    response = app_client.get(f"/api/status/{job_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "PROCESSED"

    # Clean up db
    jobs.delete_one({"job_id": job_id})


def test_get_job_status_ws(app_client, mongo_client, redis_client):

    # Create a test job in MongoDB
    job_id = str(uuid4())
    db = mongo_client[MONGODB_DB]
    jobs = db.get_collection("jobs")
    jobs.insert_one({
        "job_id": job_id,
        "filename": "test.wav",
        "file_hash": "1234567890abcdef",
        "s3_key": f"{job_id}/test.wav",
        "status": "QUEUED"
    })

    with app_client.websocket_connect(f"/api/ws/status/{job_id}") as websocket:
        websocket.send_json({"action": "subscribe"})

        response = websocket.receive_json()
        assert response["status"] == "QUEUED"

        time.sleep(2)  # Simulate some queuing delay

        # Update job status to PROCESSING
        jobs.update_one({"job_id": job_id}, {"$set": {"status": "PROCESSING"}})

        # Allow time for redis subscription to complete server-side
        time.sleep(2)

        # simulate redis update from worker
        message = {
            "status": "PROCESSING",
            "message": "Processing started",
            "percentage": 0,
        }
        redis_client.publish(
            f"process_audio_{job_id}", json.dumps(message))

        while response["status"] == "QUEUED":
            response = websocket.receive_json()

        assert response["status"] == "PROCESSING"
        assert response["message"] == "Processing started"
        assert response["percentage"] == 0

        time.sleep(10)  # Simulate processing time

        # simulate redis update from worker
        message = {
            "status": "PROCESSED",
            "message": "Done!",
            "percentage": 100,
        }
        redis_client.publish(f"process_audio_{job_id}", json.dumps(message))

        time.sleep(2)  # Allow time for WebSocket to receive message

        response = websocket.receive_json()
        assert response["status"] == "PROCESSED"
        assert response["message"] == "Done!"
        assert response["percentage"] == 100

    # Clean up db
    jobs.delete_one({"job_id": job_id})


def generate_stft_data(frames=200, bins=100):
    """
    Generate dummy STFT data.
    """
    return \
        [
            [round(random.uniform(-100, 100), 4) for _ in range(bins)]
            for _ in range(frames)
        ]


def generate_mfcc_data(frames=200, coeffs=13):
    """
    Generate dummy MFCC data.
    """
    return \
        [
            [round(random.uniform(-100, 100), 4) for _ in range(coeffs)]
            for _ in range(frames)
        ]


def test_get_features(app_client, mongo_client, s3_client):
    # Create a test job in MongoDB
    job_id = str(uuid4())
    db = mongo_client[MONGODB_DB]
    jobs = db.get_collection("jobs")
    jobs.insert_one({
        "job_id": job_id,
        "filename": "test.wav",
        "file_hash": "1234567890abcdef",
        "s3_key": f"{job_id}/test.wav",
        "status": "PROCESSED"
    })

    stft_data = generate_stft_data()
    mfcc_data = generate_mfcc_data()

    s3_client.put_object(
        Bucket=S3_BUCKET,
        Key=f"{job_id}/stft.json",
        Body=json.dumps(stft_data),
        ContentType="application/json"
    )
    s3_client.put_object(
        Bucket=S3_BUCKET,
        Key=f"{job_id}/mfcc.json",
        Body=json.dumps(mfcc_data),
        ContentType="application/json"
    )

    with app_client.stream(
            "GET", url=f"/api/features/{job_id}?stft=true") as stft_response:
        stft_response.raise_for_status()
        assert stft_response.status_code == 200
        assert stft_response.headers["Content-Type"] == "application/json"

        content = stft_response.read()
        stft_data = json.loads(content)

        assert isinstance(stft_data, list)
        assert len(stft_data) == 200  # Number of frames
        assert len(stft_data[0]) == 100  # Number of STFT bins

    with app_client.stream(
            "GET", url=f"/api/features/{job_id}?mfcc=true") as mfcc_response:
        mfcc_response.raise_for_status()
        assert mfcc_response.status_code == 200
        assert mfcc_response.headers["Content-Type"] == "application/json"

        content = mfcc_response.read()
        mfcc_data = json.loads(content)

        assert isinstance(mfcc_data, list)
        assert len(mfcc_data) == 200  # Number of frames
        assert len(mfcc_data[0]) == 13  # Number of MFCC coefficients

    # Clean up db
    jobs.delete_one({"job_id": job_id})

    # Cleanup S3
    delete_job_folder(job_id, s3_client)
