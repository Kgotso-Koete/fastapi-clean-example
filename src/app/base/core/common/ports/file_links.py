from abc import abstractmethod
from typing import Protocol

from app.base.core.common.value_objects.storage_key import StorageKey


class FileLinks(Protocol):
    """
    Port for a public file's link, and nothing else (docs/plans/12-file-storage.md, Decision 34).

    Read-only on purpose: an answer that shows an image needs its link, never the power to save or
    delete files. So the public API, which shows a user's own picture in their profile, binds this
    port and not FileStorage (AGENTS.md Clause 11.4). The storage adapters already have the method,
    so each serves both ports.
    """

    @abstractmethod
    def public_url(self, key: StorageKey) -> str:
        """The link anyone may open the public file at (Decision 15)."""
