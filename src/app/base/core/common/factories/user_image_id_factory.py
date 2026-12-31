from uuid_utils import compat as uuid_utils

from app.base.core.common.entities.user_image import UserImageId


def create_user_image_id() -> UserImageId:
    # UUID version 7, time-ordered, like every other id here (create_user_document_id).
    return UserImageId(uuid_utils.uuid7())
