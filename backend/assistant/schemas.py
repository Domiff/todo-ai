from datetime import datetime

from pydantic import BaseModel, ConfigDict


class QuestionSchema(BaseModel):
    question: str


class AnswerSchema(BaseModel):
    answer: str


class MessageSchema(BaseModel):
    id: int
    user_id: int
    chat_id: int | None
    question: str
    answer: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
