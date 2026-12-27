
from app.core.config import settings

from app.storage.object_storage.base import ObjectStorage
from app.storage.object_storage.local import LocalObjectStorage
from app.storage.object_storage.s3 import S3ObjectStorage


def get_object_storage() -> ObjectStorage:

    provider = settings.STORAGE_PROVIDER.lower()

    if provider == "local":
        return LocalObjectStorage(
            base_dir=settings.LOCAL_STORAGE_PATH
        )

    if provider == "s3":
        if not settings.AWS_S3_BUCKET:
            raise ValueError("AWS_S3_BUCKET is required")

        return S3ObjectStorage(
            bucket_name=settings.AWS_S3_BUCKET,
            region_name=settings.AWS_REGION
        )

    raise ValueError(
        f"Unsupported storage provider: {provider}"
    )
