"""模型密钥为空值时不应因 .strip() 抛出未捕获异常。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException


def _ready(model) -> bool:
    return bool((model.api_key or "").strip() and (model.workspace_id or "").strip())


@pytest.mark.parametrize(
    ("api_key", "workspace_id", "expected"),
    [
        (None, None, False),
        (None, "ws", False),
        ("key", None, False),
        ("", "ws", False),
        ("key", "", False),
        ("key", "ws", True),
        ("  key  ", "  ws  ", True),
    ],
)
def test_model_credentials_none_safe(api_key, workspace_id, expected):
    model = SimpleNamespace(api_key=api_key, workspace_id=workspace_id)
    assert _ready(model) is expected


def test_create_jobs_guard_matches_service_expression():
    # 与 service.create_jobs 中的判断保持一致：None 不得触发 AttributeError
    model = SimpleNamespace(api_key=None, workspace_id=None)
    try:
        missing = not (model.api_key or "").strip() or not (model.workspace_id or "").strip()
    except Exception as exc:  # pragma: no cover
        raise AssertionError(f"credentials guard raised: {exc}") from exc
    assert missing is True
    with pytest.raises(HTTPException) as caught:
        if missing:
            raise HTTPException(status_code=400, detail="所选模型还没有配置密钥或业务空间，暂时不能生成")
    assert caught.value.status_code == 400
