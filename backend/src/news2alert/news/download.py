"""Downloads that survive a slow or broken connection, and are checked before use."""

import asyncio
import hashlib
import os
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import httpx


class RemoteFile(NamedTuple):
    url: str
    size: int
    sha256: str = ""
    git: str = ""  # Hugging Face lists small files by their Git checksum


def _genuine(path: Path, file: RemoteFile) -> bool:
    if not path.exists() or path.stat().st_size != file.size:
        return False
    digest = hashlib.sha256() if file.sha256 else hashlib.sha1(b"blob %d\0" % file.size, usedforsecurity=False)
    with path.open("rb") as body:
        while chunk := body.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest() == (file.sha256 or file.git)


async def fetch(
    file: RemoteFile,
    path: Path,
    progress: Callable[[int], None],
    pause: float = 5,
    tries: int = 6,
    on_trouble: Callable[[str], None] = lambda problem: None,
) -> None:
    """Leaves the finished file at `path`. Raises OSError after `tries` attempts in a row without progress."""
    if await asyncio.to_thread(_genuine, path, file):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    failures = 0
    problem = "no answer"
    async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(30)) as client:
        while failures < tries:
            have = part.stat().st_size if part.exists() else 0
            if have > file.size:
                part.unlink()
                have = 0
            before = have
            if have < file.size:
                try:
                    headers = {"Accept-Encoding": "identity"} | ({"Range": f"bytes={have}-"} if have else {})
                    async with client.stream("GET", file.url, headers=headers) as answer:
                        answer.raise_for_status()
                        if answer.status_code != 206:
                            have = 0
                        with part.open("ab" if have else "wb") as body:
                            async for chunk in answer.aiter_raw():
                                body.write(chunk)
                                have += len(chunk)
                                if have > file.size:
                                    raise httpx.RemoteProtocolError("the file is larger than expected")
                                progress(have)
                except httpx.HTTPError as error:
                    problem = str(error) or type(error).__name__
                    on_trouble(problem)
            if have == file.size:
                if await asyncio.to_thread(_genuine, part, file):
                    os.replace(part, path)
                    return
                part.unlink()
                problem = "the file does not match its checksum"
                failures += 1
            elif have <= before:
                failures += 1
            await asyncio.sleep(pause * failures)
    raise OSError(f"download failed: {problem}")
