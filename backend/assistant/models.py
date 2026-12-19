from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.infrastructures.postgresql import Base


class Chat(Base):
    __tablename__ = "chats"

    user_id: Mapped[int] = mapped_column(unique=True)
    messages: Mapped[list[Message]] = relationship(
        back_populates="chat", cascade="all, delete-orphan"
    )


class Message(Base):
    __tablename__ = "messages"

    user_id: Mapped[int] = mapped_column(index=True)
    chat_id: Mapped[int] = mapped_column(
        ForeignKey("chats.id", ondelete="CASCADE"), index=True
    )
    question: Mapped[str]
    answer: Mapped[str]
    chat: Mapped[Chat] = relationship(back_populates="messages")
