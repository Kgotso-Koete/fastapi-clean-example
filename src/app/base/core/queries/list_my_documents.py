from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.queries.ports.user_document_reader import ListUserDocumentsQm, UserDocumentReader


class ListMyDocuments:
    """
    Lists the logged-in user's own documents, newest first (docs/plans/12-file-storage.md, Step 6;
    FIL.D3.US.J2.A2). Scoped to the current user by construction, like ListApiKeys: there is no
    user id to ask for, so nobody can ask for someone else's.
    """

    def __init__(self, current_user_service: CurrentUserService, user_document_reader: UserDocumentReader) -> None:
        self._current_user_service = current_user_service
        self._user_document_reader = user_document_reader

    async def execute(self) -> ListUserDocumentsQm:
        user = await self._current_user_service.get_current_user()
        return await self._user_document_reader.list_by_user(user.id_)
