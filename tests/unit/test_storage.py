
import pytest
from pathlib import Path

from app.storage.object_storage.local import LocalObjectStorage


@pytest.mark.asyncio
async def test_local_storage_upload_download_delete(tmp_path):

    storage = LocalObjectStorage(
        base_dir=str(tmp_path / "documents")
    )

    source = tmp_path / "source.txt"
    destination = tmp_path / "downloaded.txt"

    source.write_text(
        "Enterprise RAG storage test",
        encoding="utf-8"
    )

    result = await storage.upload(
        source,
        "test.txt"
    )

    assert await storage.exists("test.txt")
    assert result.endswith("test.txt")

    await storage.download(
        "test.txt",
        destination
    )

    assert destination.read_text(
        encoding="utf-8"
    ) == "Enterprise RAG storage test"

    await storage.delete("test.txt")

    assert not await storage.exists("test.txt")


@pytest.mark.asyncio
async def test_local_storage_rejects_path_traversal(tmp_path):

    storage = LocalObjectStorage(
        base_dir=str(tmp_path / "documents")
    )

    with pytest.raises(ValueError):
        await storage.exists("../secret.txt")
