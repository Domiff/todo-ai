from typing import Annotated

from fastapi import Depends

from backend.assistant.services import AssistantService
from backend.core.depends import SessionDep


def get_assistant_service(session: SessionDep) -> AssistantService:
    return AssistantService(session)


AssistantServiceDep = Annotated[AssistantService, Depends(get_assistant_service)]
