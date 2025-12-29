import aioboto3
import boto3
import os
from pathlib import Path
from typing import BinaryIO

S3_ENDPOINT = os.getenv("S3_ENDPOINT", "http://minio.dev.proxmox.homelab:9000")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY", "pyspek-dev")
S3_SECRET_KEY = os.getenv(
    "S3_SECRET_KEY", "46e9e31555a03b8ebbeb0b012aed188724e5b933c5fbcccb418bdb20acd35930")


def get_s3_client():
    """Returns the S3 client."""
    s3_session = aioboto3.Session()
    return s3_session.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET_KEY,
    )
