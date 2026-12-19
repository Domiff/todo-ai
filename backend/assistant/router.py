from fastapi import APIRouter

from backend.assistant.depends import AssistantServiceDep
from backend.assistant.schemas import AnswerSchema, MessageSchema, QuestionSchema
from backend.core.depends import CurrentUserIdDep

router = APIRouter(prefix="/ai", tags=["AI"])


@router.post("/chat")
async def ask(
    question: QuestionSchema,
    current_user_id: CurrentUserIdDep,
    service: AssistantServiceDep,
) -> AnswerSchema:
    return await service.get_answer(question, current_user_id)


@router.get("/chat")
async def list_messages(
    current_user_id: CurrentUserIdDep,
    service: AssistantServiceDep,
) -> list[MessageSchema]:
    return await service.get_messages(current_user_id)
