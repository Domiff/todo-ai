from backend.admin.base import BaseAdmin
from backend.assistant.models import Chat, Message


class ChatAdmin(BaseAdmin, model=Chat):
    column_list = [
        Chat.id,
        Chat.user_id,
        Chat.created_at,
        Chat.updated_at,
    ]
    column_details_list = [
        Chat.id,
        Chat.user_id,
        Chat.created_at,
        Chat.updated_at,
    ]
    column_labels = {
        Chat.id: "Unique identifier",
        Chat.user_id: "User ID",
        Chat.created_at: "Created at",
        Chat.updated_at: "Updated at",
    }
    column_searchable_list = [Chat.user_id]
    column_sortable_list = [
        Chat.id,
        Chat.user_id,
        Chat.created_at,
        Chat.updated_at,
    ]

    icon = "fa-solid fa-comments"
    category = "Assistant"
    category_icon = "fa-solid fa-robot"

    name = "Chat"
    name_plural = "Chats"


class MessageAdmin(BaseAdmin, model=Message):
    column_list = [
        Message.id,
        Message.user_id,
        Message.chat_id,
        Message.question,
        Message.created_at,
    ]
    column_details_list = [
        Message.id,
        Message.user_id,
        Message.chat_id,
        Message.question,
        Message.answer,
        Message.created_at,
        Message.updated_at,
    ]
    column_labels = {
        Message.id: "Unique identifier",
        Message.user_id: "User ID",
        Message.chat_id: "Chat ID",
        Message.question: "Question",
        Message.answer: "Answer",
        Message.created_at: "Created at",
        Message.updated_at: "Updated at",
    }
    column_searchable_list = [
        Message.user_id,
        Message.question,
        Message.answer,
    ]
    column_sortable_list = [
        Message.id,
        Message.user_id,
        Message.chat_id,
        Message.created_at,
    ]

    icon = "fa-solid fa-message"
    category = "Assistant"
    category_icon = "fa-solid fa-robot"

    name = "Message"
    name_plural = "Messages"
