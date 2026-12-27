
import asyncio
from pathlib import Path

import boto3

from app.storage.object_storage.base import ObjectStorage


class S3ObjectStorage(ObjectStorage):

    def __init__(
        self,
        bucket_name: str,
        region_name: str
    ):
        if not bucket_name:
            raise ValueError("S3 bucket name is required")

        self.bucket_name = bucket_name

        self.client = boto3.client(
            "s3",
            region_name=region_name
        )

    async def upload(
        self,
        source_path: Path,
        object_key: str
    ) -> str:
        await asyncio.to_thread(
            self.client.upload_file,
            str(source_path),
            self.bucket_name,
            object_key
        )

        return f"s3://{self.bucket_name}/{object_key}"

    async def download(
        self,
        object_key: str,
        destination_path: Path
    ) -> None:
        destination_path.parent.mkdir(parents=True, exist_ok=True)

        await asyncio.to_thread(
            self.client.download_file,
            self.bucket_name,
            object_key,
            str(destination_path)
        )

    async def delete(self, object_key: str) -> None:
        await asyncio.to_thread(
            self.client.delete_object,
            Bucket=self.bucket_name,
            Key=object_key
        )

    async def exists(self, object_key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            await asyncio.to_thread(
                self.client.head_object,
                Bucket=self.bucket_name,
                Key=object_key
            )
            return True

        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")

            if code in {"404", "NoSuchKey", "NotFound"}:
                return False

            raise
