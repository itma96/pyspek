from typing import Optional
from datetime import datetime


class JobRepository:
    """Repository for managing job data in MongoDB.
    """

    def __init__(self, db):
        self.db = db
        self.collection = self.db["jobs"]

    async def insert_job(self, job_data: dict) -> str:
        job_data["created_at"] = datetime.now()
        result = await self.collection.insert_one(job_data)
        return str(result.inserted_id)

    async def get_all(self) -> list:
        return await self.collection.find().to_list(length=None)

    async def get_job_by_id(self, job_id: str) -> Optional[dict]:
        return await self.collection.find_one({"job_id": job_id})

    async def job_exists_by_hash(self, file_hash: str) -> Optional[dict]:
        return await self.collection.find_one({"file_hash": file_hash})

    async def update_job(self, job_id: str, update_fields: dict) -> bool:
        result = await self.collection.update_one(
            {"job_id": job_id},
            {"$set": {**update_fields, "updated_at": datetime.now()}}
        )
        return result.modified_count > 0

    async def delete_job_by_id(self, job_id: str) -> bool:
        result = await self.collection.delete_one({"job_id": job_id})
        return result.deleted_count > 0
