from datetime import UTC, datetime
from uuid import uuid4

import pytest

from backend.assistant.services import AssistantService
from backend.infrastructures.rabbitmq import Event
from backend.rag.handlers import handle_task_event
from backend.rag.schemas import SearchResult, TaskData, TaskEventTypes
from backend.rag.services import qdrant_service
from backend.rag.stores import qdrant_store
from tests.conftest import get_payload, make_task


class TestTaskText:
    def test_joins_title_body_and_category(self, faker):
        task = TaskData(
            task_id=1,
            user_id=1,
            title="Buy milk",
            body="2 liters",
            deadline=datetime.now(UTC),
            category="home",
        )

        assert task.to_text() == "Buy milk\n2 liters\nКатегория: home"

    def test_omits_empty_body_and_category(self):
        task = TaskData(
            task_id=1,
            user_id=1,
            title="Only title",
            deadline=datetime.now(UTC),
        )

        assert task.to_text() == "Only title"


class TestBuildContext:
    def test_empty_results(self):
        assert AssistantService._build_context([]) == "Подходящих задач не найдено."

    def test_joins_task_texts(self):
        results = [
            SearchResult(task_id=1, score=0.9, text="first"),
            SearchResult(task_id=2, score=0.8, text="second"),
        ]

        assert AssistantService._build_context(results) == (
            "Задача 1:\nfirst\n\nЗадача 2:\nsecond"
        )


class TestIndexTask:
    async def test_upserts_new_task(self, user_id: int, faker):
        task = make_task(user_id, faker)

        await qdrant_service.index_task(task)

        assert await qdrant_store.get_text(task.task_id) == task.to_text()

    async def test_updates_payload_when_text_is_unchanged(self, user_id: int, faker):
        task = make_task(user_id, faker)
        await qdrant_service.index_task(task)
        changed = task.model_copy(update={"completed": True, "priority": 1})

        await qdrant_service.index_task(changed)

        payload = await get_payload(task.task_id)
        assert payload is not None
        assert payload["completed"] is True
        assert payload["priority"] == 1
        assert await qdrant_store.get_text(task.task_id) == task.to_text()

    async def test_reembeds_when_text_changes(self, user_id: int, faker):
        task = make_task(user_id, faker, title="old")
        await qdrant_service.index_task(task)
        changed = task.model_copy(update={"title": "new"})

        await qdrant_service.index_task(changed)

        text = await qdrant_store.get_text(task.task_id)
        assert text is not None
        assert text.startswith("new")

    async def test_delete_removes_point(self, user_id: int, faker):
        task = make_task(user_id, faker)
        await qdrant_service.index_task(task)

        await qdrant_service.delete_task(task.task_id)

        assert await qdrant_store.get_text(task.task_id) is None


class TestSearch:
    async def test_finds_indexed_task(self, user_id: int, faker):
        task = make_task(user_id, faker, title="buy milk", body="2 liters")
        await qdrant_service.index_task(task)

        results = await qdrant_service.search_tasks("buy milk", user_id)

        assert any(result.task_id == task.task_id for result in results)
        assert any("buy milk" in result.text for result in results)

    async def test_filters_by_user_id(self, user_id: int, faker):
        other_id = faker.unique.random_int(min=1, max=2_000_000_000)
        own = make_task(user_id, faker, title="own-task")
        foreign = make_task(other_id, faker, title="foreign-task")
        await qdrant_service.index_task(own)
        await qdrant_service.index_task(foreign)

        results = await qdrant_service.search_tasks("own-task", user_id)

        ids = {result.task_id for result in results}
        assert own.task_id in ids
        assert foreign.task_id not in ids


class TestHandleTaskEvent:
    async def test_created_indexes_task(self, user_id: int, faker):
        task = make_task(user_id, faker)

        await handle_task_event(_event_bytes(TaskEventTypes.CREATED_EVENT, task))

        assert await qdrant_store.get_text(task.task_id) == task.to_text()

    async def test_updated_indexes_task(self, user_id: int, faker):
        task = make_task(user_id, faker)

        await handle_task_event(_event_bytes(TaskEventTypes.UPDATED_EVENT, task))

        assert await qdrant_store.get_text(task.task_id) == task.to_text()

    async def test_deleted_removes_task(self, user_id: int, faker):
        task = make_task(user_id, faker)
        await qdrant_service.index_task(task)

        await handle_task_event(_event_bytes(TaskEventTypes.DELETED_EVENT, task))

        assert await qdrant_store.get_text(task.task_id) is None

    async def test_unknown_event_type_is_rejected(self, user_id: int, faker):
        task = make_task(user_id, faker)

        with pytest.raises(ValueError, match="Unexpected event type"):
            await handle_task_event(_event_bytes("todo.task.unknown.v1", task))


def _event_bytes(event_type: str, task: TaskData) -> bytes:
    return (
        Event[TaskData](
            specversion="1.0",
            id=uuid4(),
            source="todo-api",
            type=event_type,
            time=datetime.now(UTC),
            subject=f"tasks/{task.task_id}",
            datacontenttype="application/json",
            data=task,
        )
        .model_dump_json()
        .encode()
    )
