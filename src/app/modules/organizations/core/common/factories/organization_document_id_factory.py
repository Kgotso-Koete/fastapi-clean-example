from uuid_utils import compat as uuid_utils

from app.modules.organizations.core.common.entities.organization_document import OrganizationDocumentId


def create_organization_document_id() -> OrganizationDocumentId:
    return OrganizationDocumentId(uuid_utils.uuid7())
