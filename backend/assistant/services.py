from string import Template

from sqlalchemy.ext.asyncio import AsyncSession

from backend.assistant.repositories import ChatRepository, MessageRepository
from backend.assistant.schemas import AnswerSchema, MessageSchema, QuestionSchema
from backend.core.http import http_client_manager
from backend.core.settings import settings
from backend.rag.schemas import SearchResult
from backend.rag.services import qdrant_service

SYSTEM_PROMPT = Template(
    """
    Ты — помощник в приложении задач. Отвечай кратко, по-русски.
    Отвечай только по задачам пользователя из списка ниже.
    Если в списке нет ответа — так и скажи, ничего не выдумывай.
    
    Задачи пользователя:
    $context
    """
)


class AssistantService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.chat_repo = ChatRepository(self.session)
        self.message_repo = MessageRepository(self.session)

    async def _ask(self, messages: list[dict]) -> str:
        client = http_client_manager.get_client()
        response = await client.post(
            f"{settings.ai.AI_URL}/chat/completions",
            headers={"Authorization": f"Bearer {settings.ai.API_KEY}"},
            json={
                "model": settings.ai.MODEL,
                "messages": messages,
            },
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    @staticmethod
    def _build_context(results: list[SearchResult]) -> str:
        if not results:
            return "Подходящих задач не найдено."
        return "\n\n".join(f"Задача {r.task_id}:\n{r.text}" for r in results)

    async def get_answer(self, question: QuestionSchema, user_id: int) -> AnswerSchema:
        chat = await self.chat_repo.get_or_create(user_id)
        history = await self.message_repo.list_by_chat(chat.id)
        results = await qdrant_service.search_tasks(
            question=question.question, user_id=user_id
        )
        messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT.substitute(
                    context=self._build_context(results)
                ),
            }
        ]
        for message in history:
            messages.append({"role": "user", "content": message.question})
            messages.append({"role": "assistant", "content": message.answer})
        messages.append({"role": "user", "content": question.question})

        answer = await self._ask(messages)
        await self.message_repo.create(
            {
                "user_id": user_id,
                "chat_id": chat.id,
                "question": question.question,
                "answer": answer,
            }
        )
        return AnswerSchema(answer=answer)

    async def get_messages(self, user_id: int) -> list[MessageSchema]:
        chat = await self.chat_repo.get_by_user_id(user_id)
        if chat is None:
            return []
        messages = await self.message_repo.list_by_chat(chat.id)
        return [MessageSchema.model_validate(message) for message in messages]
