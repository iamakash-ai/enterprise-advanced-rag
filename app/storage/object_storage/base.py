
from abc import ABC, abstractmethod
from pathlib import Path


class ObjectStorage(ABC):

    @abstractmethod
    async def upload(
        self,
        source_path: Path,
        object_key: str
    ) -> str:
        pass

    @abstractmethod
    async def download(
        self,
        object_key: str,
        destination_path: Path
    ) -> None:
        pass

    @abstractmethod
    async def delete(self, object_key: str) -> None:
        pass

    @abstractmethod
    async def exists(self, object_key: str) -> bool:
        pass
