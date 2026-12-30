from uuid_utils import compat as uuid_utils

from app.modules.organizations.core.common.entities.organization_image import OrganizationImageId


def create_organization_image_id() -> OrganizationImageId:
    return OrganizationImageId(uuid_utils.uuid7())
