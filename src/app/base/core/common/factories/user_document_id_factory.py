from uuid_utils import compat as uuid_utils

from app.base.core.common.entities.user_document import UserDocumentId


def create_user_document_id() -> UserDocumentId:
    # UUID version 7, time-ordered, like every other id here (create_api_key_id).
    return UserDocumentId(uuid_utils.uuid7())
