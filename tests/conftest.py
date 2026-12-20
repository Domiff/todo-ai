import os
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta

os.environ.setdefault("AUTH_URL", "http://todo-auth.test")

import pytest
from httpx import ASGITransport, AsyncClient
from qdrant_client import AsyncQdrantClient
from sqlalchemy import select

from backend.assistant.models import Chat
from backend.assistant.services import AssistantService
from backend.core.depends import get_current_user_id
from backend.infrastructures import qdrant as qdrant_mod
from backend.infrastructures.postgresql import session_maker
from backend.main import app
from backend.rag.schemas import TaskData
from backend.rag.stores import qdrant_store

type UserIdFactory = Callable[[], int]


@pytest.fixture(scope="session", autouse=True)
async def qdrant_memory() -> AsyncIterator[AsyncQdrantClient]:
    mem = AsyncQdrantClient(location=":memory:")
    qdrant_mod.client = mem
    qdrant_store.collection = "tasks_test"
    await qdrant_store.ensure_collection()
    yield mem
    await mem.close()
    qdrant_mod.client = None


@pytest.fixture(autouse=True)
async def _reset_qdrant(qdrant_memory: AsyncQdrantClient) -> AsyncIterator[None]:
    yield
    if await qdrant_memory.collection_exists(qdrant_store.collection):
        await qdrant_memory.delete_collection(qdrant_store.collection)
    await qdrant_store.ensure_collection()


@pytest.fixture(autouse=True)
def ask_llm(monkeypatch) -> list[list[dict]]:
    calls: list[list[dict]] = []

    async def fake_ask(self, messages: list[dict]) -> str:
        calls.append(messages)
        return "mocked-answer"

    monkeypatch.setattr(AssistantService, "_ask", fake_ask)
    return calls


@pytest.fixture
def user_id(faker) -> int:
    return faker.unique.random_int(min=1, max=2_000_000_000)


@pytest.fixture
async def make_user_id(faker) -> AsyncIterator[UserIdFactory]:
    user_ids: list[int] = []

    def _make() -> int:
        extra_id = faker.unique.random_int(min=1, max=2_000_000_000)
        user_ids.append(extra_id)
        return extra_id

    yield _make
    await _cleanup(user_ids)


@pytest.fixture
async def client(user_id: int) -> AsyncIterator[AsyncClient]:
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as instance:
        yield instance
    app.dependency_overrides.clear()
    await _cleanup([user_id])


def make_task(user_id: int, faker, **kwargs) -> TaskData:
    fields = {
        "task_id": faker.unique.random_int(min=1, max=2_000_000_000),
        "user_id": user_id,
        "title": faker.sentence(nb_words=4),
        "body": faker.paragraph(),
        "completed": False,
        "deadline": datetime.now(UTC) + timedelta(days=1),
        "priority": 2,
        "category": faker.word(),
    }
    fields.update(kwargs)
    return TaskData(**fields)


async def get_payload(task_id: int) -> dict | None:
    points = await qdrant_store.client.retrieve(
        collection_name=qdrant_store.collection,
        ids=[task_id],
        with_payload=True,
    )
    if not points:
        return None
    return points[0].payload


async def _cleanup(user_ids: list[int]) -> None:
    if not user_ids:
        return
    async with session_maker() as session:
        chats = (
            await session.scalars(select(Chat).where(Chat.user_id.in_(user_ids)))
        ).all()
        for chat in chats:
            await session.delete(chat)
        await session.commit()
