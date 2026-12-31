from typing import NewType
from uuid import UUID

from app.base.core.common.entities.base import Entity
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.utc_datetime import UtcDatetime

# The NewType lives beside its entity, as ApiKeyId does.
UserDocumentId = NewType("UserDocumentId", UUID)


class UserDocument(Entity[UserDocumentId]):
    """
    One of a user's private documents (docs/plans/12-file-storage.md, D3; FIL.D3.US.J2.A1): a
    StoredFile, with the seven facts every stored file has (Decision 25), plus whose it is and when
    it was uploaded. Only its owner may list, download or delete it.

    Its own aggregate, pointed at by the user's id, not a field of User (Decision 26): a user's
    documents are private and can grow to the limit, so they aren't loaded with every user.
    """

    def __init__(
        self,
        *,
        id_: UserDocumentId,
        user_id: UserId,
        stored_file: StoredFile,
        created_at: UtcDatetime,
    ) -> None:
        super().__init__(id_=id_)
        self.user_id = user_id
        self.stored_file = stored_file
        self._created_at = created_at

    @property
    def created_at(self) -> UtcDatetime:
        return self._created_at
