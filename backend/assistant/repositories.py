from collections.abc import Sequence
from typing import Any

from sqlalchemy import select

from backend.assistant.models import Chat, Message
from backend.infrastructures.postgresql import BaseRepository


class ChatRepository(BaseRepository):
    async def create(self, data: dict[str, Any]) -> Chat:
        chat = Chat(**data)
        self.session.add(chat)
        await self.session.flush()
        return chat

    async def get_by_user_id(self, user_id: int) -> Chat | None:
        query = select(Chat).where(Chat.user_id == user_id)
        return await self.session.scalar(query)

    async def get_or_create(self, user_id: int) -> Chat:
        chat = await self.get_by_user_id(user_id)
        if chat is None:
            return await self.create({"user_id": user_id})
        return chat


class MessageRepository(BaseRepository):
    async def create(self, data: dict[str, Any]) -> Message:
        message = Message(**data)
        self.session.add(message)
        await self.session.flush()
        return message

    async def list_by_chat(self, chat_id: int) -> Sequence[Message]:
        query = select(Message).where(Message.chat_id == chat_id).order_by(Message.id)
        messages = await self.session.scalars(query)
        return messages.all()
