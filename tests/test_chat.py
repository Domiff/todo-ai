from fastapi import HTTPException, status
from httpx import AsyncClient

from backend.core.depends import get_current_user_id
from backend.main import app
from backend.rag.services import qdrant_service
from tests.conftest import UserIdFactory, make_task


class TestAsk:
    async def test_returns_mocked_answer(
        self, client: AsyncClient, faker, ask_llm: list[list[dict]]
    ):
        question = faker.sentence()

        response = await client.post("/ai/chat", json={"question": question})

        assert response.status_code == 200
        assert response.json() == {"answer": "mocked-answer"}
        assert ask_llm[-1][-1] == {"role": "user", "content": question}

    async def test_puts_found_tasks_in_system_prompt(
        self,
        client: AsyncClient,
        user_id: int,
        faker,
        ask_llm: list[list[dict]],
    ):
        task = make_task(user_id, faker)
        await qdrant_service.index_task(task)

        await client.post("/ai/chat", json={"question": faker.sentence()})

        system = ask_llm[-1][0]["content"]
        assert f"Задача {task.task_id}:" in system
        assert task.title in system
        assert task.body in system

    async def test_empty_search_is_stated_in_prompt(
        self, client: AsyncClient, faker, ask_llm: list[list[dict]]
    ):
        await client.post("/ai/chat", json={"question": faker.sentence()})

        assert "Подходящих задач не найдено." in ask_llm[-1][0]["content"]

    async def test_does_not_include_another_users_tasks(
        self,
        client: AsyncClient,
        user_id: int,
        make_user_id: UserIdFactory,
        faker,
        ask_llm: list[list[dict]],
    ):
        own = make_task(user_id, faker, title="own-task")
        foreign = make_task(make_user_id(), faker, title="foreign-task")
        await qdrant_service.index_task(own)
        await qdrant_service.index_task(foreign)

        await client.post("/ai/chat", json={"question": faker.sentence()})

        system = ask_llm[-1][0]["content"]
        assert "own-task" in system
        assert "foreign-task" not in system

    async def test_sends_chat_history_on_second_question(
        self, client: AsyncClient, faker, ask_llm: list[list[dict]]
    ):
        first = faker.sentence()
        second = faker.sentence()

        await client.post("/ai/chat", json={"question": first})
        await client.post("/ai/chat", json={"question": second})

        messages = ask_llm[-1]
        assert {"role": "user", "content": first} in messages
        assert {"role": "assistant", "content": "mocked-answer"} in messages
        assert messages[-1] == {"role": "user", "content": second}

    async def test_missing_question_is_rejected(self, client: AsyncClient):
        response = await client.post("/ai/chat", json={})

        assert response.status_code == 422

    async def test_unauthorized_is_rejected(self, client: AsyncClient, faker):
        async def deny():
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)

        app.dependency_overrides[get_current_user_id] = deny
        response = await client.post("/ai/chat", json={"question": faker.sentence()})

        assert response.status_code == 401


class TestListMessages:
    async def test_empty_without_chat(self, client: AsyncClient):
        response = await client.get("/ai/chat")

        assert response.status_code == 200
        assert response.json() == []

    async def test_returns_saved_turns(self, client: AsyncClient, user_id: int, faker):
        question = faker.sentence()
        await client.post("/ai/chat", json={"question": question})

        response = await client.get("/ai/chat")

        assert response.status_code == 200
        body = response.json()
        assert len(body) == 1
        assert body[0]["user_id"] == user_id
        assert body[0]["question"] == question
        assert body[0]["answer"] == "mocked-answer"

    async def test_does_not_return_another_users_messages(
        self,
        client: AsyncClient,
        make_user_id: UserIdFactory,
        faker,
    ):
        await client.post("/ai/chat", json={"question": faker.sentence()})
        other_id = make_user_id()
        app.dependency_overrides[get_current_user_id] = lambda: other_id

        response = await client.get("/ai/chat")

        assert response.status_code == 200
        assert response.json() == []
