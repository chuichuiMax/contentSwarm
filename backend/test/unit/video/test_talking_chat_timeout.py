"""口播旁白和分镜的对话超时与重试。"""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from yuxi.video import talking

pytestmark = pytest.mark.asyncio


class _FakeChatModel:
    def __init__(self, outcomes: list[object]):
        self.outcomes = list(outcomes)
        self.calls = 0

    async def ainvoke(self, _messages):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _patch_chat_model(monkeypatch, model: _FakeChatModel) -> None:
    monkeypatch.setattr(talking, "resolve_chat_model_spec", lambda _spec: "test-chat")
    monkeypatch.setattr(talking, "load_chat_model", lambda **_kwargs: model)


async def test_talking_chat_timeout_is_180_seconds():
    assert talking.CHAT_TIMEOUT_SECONDS == 180
    assert talking.CHAT_TIMEOUT_ATTEMPTS == 2


async def test_talking_chat_retries_once_after_timeout(monkeypatch):
    model = _FakeChatModel([TimeoutError(), SimpleNamespace(content="镜1｜约5秒")])
    _patch_chat_model(monkeypatch, model)

    text = await talking._chat_text("写分镜", "按提示词写分镜")

    assert text == "镜1｜约5秒"
    assert model.calls == 2


async def test_talking_chat_fails_after_second_timeout(monkeypatch):
    model = _FakeChatModel([TimeoutError(), TimeoutError()])
    _patch_chat_model(monkeypatch, model)

    with pytest.raises(HTTPException) as exc:
        await talking._chat_text("写分镜", "按提示词写分镜")

    assert exc.value.status_code == 400
    assert exc.value.detail == "生成超时，请稍后重试"
    assert model.calls == 2
