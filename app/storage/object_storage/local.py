import asyncio
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.storage.object_storage.base import ObjectStorage


def _copy_atomic(source: Path, destination: Path) -> None:
    temporary = None
    try:
        with NamedTemporaryFile(dir=destination.parent, prefix=".object-", delete=False) as file:
            temporary = Path(file.name)
        shutil.copyfile(source, temporary)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class LocalObjectStorage(ObjectStorage):

    def __init__(self, base_dir: str = "storage/documents"):
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_key(self, object_key: str) -> Path:
        key_path = Path(object_key)

        if key_path.is_absolute() or ".." in key_path.parts:
            raise ValueError("Invalid object key")

        target = (self.base_dir / key_path).resolve()

        if not target.is_relative_to(self.base_dir):
            raise ValueError("Invalid object key")

        return target

    async def upload(
        self,
        source_path: Path,
        object_key: str
    ) -> str:
        destination = self._resolve_key(object_key)
        destination.parent.mkdir(parents=True, exist_ok=True)

        await asyncio.to_thread(
            _copy_atomic,
            source_path,
            destination
        )

        return str(destination)

    async def download(
        self,
        object_key: str,
        destination_path: Path
    ) -> None:
        source = self._resolve_key(object_key)

        if not source.is_file():
            raise FileNotFoundError(object_key)

        destination_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        await asyncio.to_thread(
            shutil.copyfile,
            source,
            destination_path
        )

    async def delete(self, object_key: str) -> None:
        target = self._resolve_key(object_key)

        if target.exists():
            await asyncio.to_thread(target.unlink)

    async def exists(self, object_key: str) -> bool:
        target = self._resolve_key(object_key)
        return await asyncio.to_thread(target.is_file)
