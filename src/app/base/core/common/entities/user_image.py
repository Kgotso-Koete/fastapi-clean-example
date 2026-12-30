from typing import NewType
from uuid import UUID

from app.base.core.common.entities.base import Entity
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.utc_datetime import UtcDatetime

# The NewType lives beside its entity, as UserDocumentId does.
UserImageId = NewType("UserImageId", UUID)


class UserImage(Entity[UserImageId]):
    """
    One image in a user's `images` field (docs/plans/12-file-storage.md, D1; Decision 26): a child
    entity of User, never loaded or changed on its own. It holds a StoredFile, the seven facts
    every stored file has (Decision 25), and when it was uploaded; its place in the list is its
    position, kept by the user's mapping. Only the user's own methods add or remove it.
    """

    def __init__(self, *, id_: UserImageId, stored_file: StoredFile, created_at: UtcDatetime) -> None:
        super().__init__(id_=id_)
        self.stored_file = stored_file
        self._created_at = created_at

    @property
    def created_at(self) -> UtcDatetime:
        return self._created_at
