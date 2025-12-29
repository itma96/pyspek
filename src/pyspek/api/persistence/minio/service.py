import io
import os
from pathlib import Path
from typing import BinaryIO, Generator

from pyspek.api.persistence.minio.client import get_s3_client

S3_BUCKET = os.getenv("S3_BUCKET", "pyspek-dev")


class MinioService:
    """Service for handling MinIO operations."""

    def __init__(self, bucket=S3_BUCKET):
        self.bucket = bucket

    async def upload_file(self, job_id: str, file: BinaryIO, filename: str, content_type: str) -> str:
        """Upload file to MinIO under {job_id}/{filename}."""

        safe_name = Path(filename).name
        key = f"{job_id}/{safe_name}"

        async with get_s3_client() as client:
            await client.upload_fileobj(
                Fileobj=file,
                Bucket=self.bucket,
                Key=key,
                ExtraArgs={"ContentType": content_type}
            )

        return key

    async def download_file(self, job_id: str, filename: str) -> Generator[bytes, None, None]:
        """
        Download file from MinIO under {job_id}/{filename}.
        Returns a generator to stream the file content.
        """

        safe_name = Path(filename).name
        key = f"{job_id}/{safe_name}"

        async with get_s3_client() as client:
            response = await client.get_object(Bucket=self.bucket, Key=key)
            data = await response['Body'].read()

            buffer = io.BytesIO(data)

            def generator():
                while True:
                    chunk = buffer.read(8192)
                    if not chunk:
                        break
                    yield chunk

            return generator()

    async def list_bucket(self) -> list:
        """List all files in the MinIO bucket."""
        async with get_s3_client() as client:
            response = await client.list_objects_v2(Bucket=self.bucket)
            return [obj['Key'] for obj in response.get('Contents', [])]
