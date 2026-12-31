from typing import NewType
from uuid import UUID

from app.base.core.common.entities.base import Entity
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.utc_datetime import UtcDatetime

# The NewType lives beside its entity, as OrganizationId does.
OrganizationImageId = NewType("OrganizationImageId", UUID)


class OrganizationImage(Entity[OrganizationImageId]):
    """
    One image in an organization's `images` field (docs/plans/12-file-storage.md, D2; Decision 26),
    the twin of base's UserImage: a child entity of Organization, never loaded or changed on its own.
    It holds a StoredFile, the seven facts every stored file has (Decision 25), and when it was
    uploaded; its place in the list is its position, kept by the organization's mapping. Only the
    organization's own methods add, remove or reorder it.
    """

    def __init__(self, *, id_: OrganizationImageId, stored_file: StoredFile, created_at: UtcDatetime) -> None:
        super().__init__(id_=id_)
        self.stored_file = stored_file
        self._created_at = created_at

    @property
    def created_at(self) -> UtcDatetime:
        return self._created_at
