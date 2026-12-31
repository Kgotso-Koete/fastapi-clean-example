from typing import NewType
from uuid import UUID

from app.base.core.common.entities.base import Entity
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.modules.organizations.core.common.entities.organization import OrganizationId

# The NewType lives beside its entity, as OrganizationImageId does.
OrganizationDocumentId = NewType("OrganizationDocumentId", UUID)


class OrganizationDocument(Entity[OrganizationDocumentId]):
    """
    One of an organization's documents (docs/plans/12-file-storage.md, D4; FIL.D4.OM.J2.A1): base's
    UserDocument twin, a StoredFile with the seven facts every stored file has (Decision 25), plus
    whose it is, who uploaded it and when. Every member may list and download it; only an Owner or
    Admin uploads or deletes it, for now (Decision 7).

    Its own aggregate, pointed at by the organization's id, not a field of Organization (Decision
    26): documents are private and can grow to the limit, so they aren't loaded with every
    organization.
    """

    def __init__(
        self,
        *,
        id_: OrganizationDocumentId,
        organization_id: OrganizationId,
        # None once the uploader's account is deleted: the document stays with its organization
        # (Decision 18; FIL.D6.SY.J1.A1).
        uploaded_by_user_id: UserId | None,
        stored_file: StoredFile,
        created_at: UtcDatetime,
    ) -> None:
        super().__init__(id_=id_)
        self.organization_id = organization_id
        self.uploaded_by_user_id = uploaded_by_user_id
        self.stored_file = stored_file
        self._created_at = created_at

    @property
    def created_at(self) -> UtcDatetime:
        return self._created_at
