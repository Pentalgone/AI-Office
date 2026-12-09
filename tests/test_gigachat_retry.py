import asyncio

import pytest

import app.llm.gigachat as gigachat_module
from app.llm.gigachat import GigaChatClient, GigaChatError


class FakeResponse:
    def __init__(self, status_code, headers=None, payload=None):
        self.status_code = status_code
        self.headers = headers or {}
        self.payload = payload or {
            "choices": [{"message": {"content": "Успешный ответ"}}]
        }

    def raise_for_status(self):
        if self.status_code >= 400:
            raise gigachat_module.httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=gigachat_module.httpx.Request("POST", "https://example.test"),
                response=gigachat_module.httpx.Response(self.status_code),
            )

    def json(self):
        return self.payload


class FakeAsyncClient:
    def __init__(self, responses):
        self.responses = iter(responses)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def post(self, *args, **kwargs):
        return next(self.responses)


def make_client(monkeypatch, responses, delays):
    client = GigaChatClient.__new__(GigaChatClient)

    async def fake_token():
        return "test-token"

    async def fake_sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(client, "_get_access_token", fake_token)
    monkeypatch.setattr(
        gigachat_module.httpx,
        "AsyncClient",
        lambda timeout: FakeAsyncClient(responses),
    )
    monkeypatch.setattr(gigachat_module.asyncio, "sleep", fake_sleep)
    return client


def test_gigachat_retries_429_using_retry_after(monkeypatch):
    delays = []
    client = make_client(
        monkeypatch,
        [
            FakeResponse(429, {"Retry-After": "3"}),
            FakeResponse(200),
        ],
        delays,
    )

    result = asyncio.run(client.chat("Проверка", "GigaChat-3-Pro"))

    assert result == "Успешный ответ"
    assert delays == [3.0]


def test_gigachat_uses_exponential_backoff_without_retry_after(monkeypatch):
    delays = []
    client = make_client(
        monkeypatch,
        [
            FakeResponse(429),
            FakeResponse(429),
            FakeResponse(200),
        ],
        delays,
    )

    result = asyncio.run(client.chat("Проверка", "GigaChat-3-Pro"))

    assert result == "Успешный ответ"
    assert delays == [2.0, 4.0]


def test_gigachat_stops_after_maximum_429_attempts(monkeypatch):
    delays = []
    client = make_client(
        monkeypatch,
        [FakeResponse(429) for _ in range(gigachat_module.MAX_CHAT_ATTEMPTS)],
        delays,
    )

    with pytest.raises(GigaChatError, match="после 4 попыток"):
        asyncio.run(client.chat("Проверка", "GigaChat-3-Pro"))

    assert delays == [2.0, 4.0, 8.0]
