from fastapi import Request
from sqladmin.authentication import AuthenticationBackend

from backend.core.http import http_client_manager
from backend.core.settings import settings


class AdminAuth(AuthenticationBackend):
    @staticmethod
    async def _get_account(access: str) -> dict | None:
        if not access:
            return None

        response = await http_client_manager.get_client().post(
            f"{settings.auth.AUTH_URL}/auth/verify",
            headers={"Authorization": f"Bearer {access}"},
        )
        if response.status_code != 200:
            return None

        account = response.json()
        if not account.get("is_active") or not account.get("is_superuser"):
            return None
        return account

    async def login(self, request: Request) -> bool:
        form = await request.form()
        response = await http_client_manager.get_client().post(
            f"{settings.auth.AUTH_URL}/auth/login",
            json={
                "email": str(form.get("email", "")),
                "password": str(form.get("password", "")),
            },
        )
        if response.status_code != 200:
            return False

        account = await self._get_account(response.json().get("access", ""))
        if account is None:
            return False

        request.session.update({"user": account["email"]})
        return True

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return bool(request.session.get("user"))
