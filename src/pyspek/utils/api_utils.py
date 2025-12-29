import hashlib
from fastapi import UploadFile

async def compute_file_hash(file: UploadFile) -> str:
    hasher = hashlib.sha256()
    while chunk := await file.read(8192):
        hasher.update(chunk)
    await file.seek(0)
    return hasher.hexdigest()