from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from yuxi.content.generation import DEFAULT_DIRECT_GENERATION_PROMPT
from yuxi.content.mp_studio_direct import (
    build_content_request_payload,
    creative_style_options,
    pick_random_creative_style,
)


def test_creative_style_options_follow_the_style_sheet():
    assert [item["label"] for item in creative_style_options("CT06", "工艺施工展示")] == [
        "信息流",
        "工艺介绍",
        "专业干货型",
    ]
    assert [item["label"] for item in creative_style_options("CT02", "装修报价清单")] == [
        "项目经理掏心窝",
        "本地信任型",
        "案例证明型",
        "痛点共鸣型",
    ]
    assert [item["label"] for item in creative_style_options("CT01", "装修案例分享")] == [
        "信息流类型",
        "重点楼盘案例介绍",
        "设计风格亮点介绍",
        "设计风格亮点介绍（2）",
        "实景案例拆解型",
    ]
    assert [item["label"] for item in creative_style_options("CT06", "装修知识科普")] == [
        "实景案例拆解型",
        "极简美学设计型",
    ]
    assert [item["label"] for item in creative_style_options("CT07", "人设自荐")] == ["理性设计师"]
    assert creative_style_options("CT08", "开工") == []
    assert [item["label"] for item in creative_style_options("CT03", "装修避坑分享")] == [
        "项目经理掏心窝",
        "本地信任型",
        "案例证明型",
        "痛点共鸣型",
    ]
    assert [item["label"] for item in creative_style_options("CT04", "装修省钱攻略")] == [
        "项目经理掏心窝",
        "本地信任型",
        "案例证明型",
        "痛点共鸣型",
    ]
    assert len(creative_style_options("CT03", "")) == 4
    assert len(creative_style_options("CT06", "")) == 3
    assert len(creative_style_options("CT06", "知识科普")) == 2
    assert len(creative_style_options("CT02", "报价清单")) == 4
    assert len(creative_style_options("CT05", "施工报价")) == 4
    craft = creative_style_options("CT06", "工艺施工展示")[0]
    quote = creative_style_options("CT02", "装修报价清单")[0]
    case_share = creative_style_options("CT01", "案例分享")
    assert craft["description"] == "强调公司工艺"
    assert "根据我提供的图片" in craft["prompt"]
    assert case_share[1]["prompt"]
    assert quote["description"] == "用真诚的语气表达价格透明、团队优势"


def test_pick_random_creative_style_returns_name_and_instruction():
    style = pick_random_creative_style("CT02", "装修报价清单")
    assert style["name"] in {item["label"] for item in creative_style_options("CT02", "装修报价清单")}
    assert style["instruction"]


def test_build_content_request_payload_matches_studio_shape():
    employee = SimpleNamespace(
        name="张三",
        employee_code="E001",
        login_account="13900000000",
        gender="male",
        age=32,
        role="项目经理",
        current_branch="长沙店",
        current_department="设计部",
    )
    user = SimpleNamespace(uid="u1", username="张三", phone_number="13900000000", role="项目经理", department_id=None)
    payload = build_content_request_payload(
        employee=employee,
        user=user,
        content_type_name="工艺施工展示",
        content_type_id="ct-id",
        content_type_code="CT06",
        business_variables={
            "楼盘信息": "星河湾",
            "外框面积": "50-70㎡",
            "项目阶段": "水电阶段",
            "工艺名称": "强弱电布管",
        },
    )
    assert payload["contentType"]["contentTypeCode"] == "CT06"
    assert payload["facts"]["case_background"] == "星河湾"
    assert payload["facts"]["quantity"]
    assert "persona" in payload
    assert "serialNo" not in payload
    assert "employeeCode" not in payload["persona"]
    assert "name" not in payload["persona"]
    persona_fact = str(payload["facts"].get("persona_fact") or "")
    assert "张三" not in persona_fact
    assert "E001" not in persona_fact
    assert "工号" not in persona_fact


def test_build_content_request_payload_maps_start_work_to_ct08():
    employee = SimpleNamespace(
        name="张三",
        employee_code="E001",
        login_account="13900000000",
        gender="male",
        age=32,
        role="项目经理",
        current_branch="长沙店",
        current_department="设计部",
    )
    payload = build_content_request_payload(
        employee=employee,
        user=SimpleNamespace(uid="u1", username="张三", phone_number="13900000000", role="项目经理", department_id=None),
        content_type_name="开工",
        content_type_id="start-work-id",
        content_type_code="NRLX0008",
        business_variables={"楼盘信息": "邦泰观宸", "所在区域": "长沙"},
    )
    assert payload["contentType"]["contentTypeCode"] == "CT08"


def test_build_content_request_payload_case_share_title_in_facts():
    employee = SimpleNamespace(
        name="张三",
        employee_code="E001",
        login_account="13900000000",
        gender="male",
        age=32,
        role="项目经理",
        current_branch="长沙店",
        current_department="设计部",
    )
    user = SimpleNamespace(uid="u1", username="张三", phone_number="13900000000", role="项目经理", department_id=None)
    payload = build_content_request_payload(
        employee=employee,
        user=user,
        content_type_name="装修案例分享",
        content_type_id="ct-id",
        content_type_code="CT01",
        business_variables={
            "楼盘信息": "新芙蓉之都",
            "外框面积": "122",
            "设计风格": "复合写意",
        },
    )
    assert payload["facts"]["result"] == "新芙蓉之都"
    assert payload["facts"]["case_subtitle"] == "122㎡复合写意实景"


@pytest.mark.asyncio
async def test_build_mp_decoration_direct_defaults(monkeypatch):
    from yuxi.content import mp_studio_direct as module

    monkeypatch.setattr(module, "pick_random_creative_style", lambda *_args, **_kwargs: {"name": "本地信任型", "instruction": "desc"})
    monkeypatch.setattr(
        module,
        "pick_random_ready_viral_asset_id",
        AsyncMock(return_value="vav_test"),
    )
    monkeypatch.setattr(
        "yuxi.services.target_audience_tag_service.enrich_studio_user_request_json",
        AsyncMock(side_effect=lambda _uid, text: text),
    )
    employee = SimpleNamespace(
        name="李四",
        employee_code="E002",
        login_account="13900000001",
        gender="female",
        age=28,
        role="设计师",
        current_branch="",
        current_department="",
    )
    user = SimpleNamespace(uid="u2", username="李四", phone_number="13900000001", role="设计师", department_id=None)
    result = await module.build_mp_decoration_direct_defaults(
        None,
        employee,
        user,
        content_type_name="装修报价清单",
        content_type_id="ct2",
        content_type_code="CT02",
        business_variables={"外框面积": "142㎡"},
    )
    assert result["viral_asset_id"] == "vav_test"
    assert result["generation_prompt"] == DEFAULT_DIRECT_GENERATION_PROMPT
    assert result["creative_style"]["name"] == "本地信任型"
    assert result["user_request"].startswith("{")


@pytest.mark.asyncio
async def test_build_mp_decoration_direct_defaults_start_work_without_viral(monkeypatch):
    from yuxi.content import mp_studio_direct as module

    async def fake_styles(_db, *, content_type_id=None, enabled_only=False, **_kwargs):
        assert content_type_id == "start-work-id"
        assert enabled_only is True
        return {
            "creative_styles": [
                {
                    "name": "楼盘&户型信息 +新房开工",
                    "description": "",
                    "prompt": "按开工现场写",
                }
            ]
        }

    async def no_viral(*_args, **_kwargs):
        raise LookupError("no ready viral assets")

    monkeypatch.setattr(module, "list_creative_styles", fake_styles)
    monkeypatch.setattr(module, "pick_random_ready_viral_asset_id", no_viral)
    monkeypatch.setattr(
        "yuxi.services.target_audience_tag_service.enrich_studio_user_request_json",
        AsyncMock(side_effect=lambda _uid, text: text),
    )
    employee = SimpleNamespace(
        name="李四",
        employee_code="E002",
        login_account="13900000001",
        gender="female",
        age=28,
        role="设计师",
        current_branch="",
        current_department="",
    )
    user = SimpleNamespace(uid="u2", username="李四", phone_number="13900000001", role="设计师", department_id=None)
    result = await module.build_mp_decoration_direct_defaults(
        object(),
        employee,
        user,
        content_type_name="开工",
        content_type_id="start-work-id",
        content_type_code="CT08",
        business_variables={"楼盘信息": "邦泰观宸", "外框面积": "122㎡"},
    )
    assert result["viral_asset_id"] == ""
    assert result["creative_style"]["name"] == "楼盘&户型信息 +新房开工"
    assert result["creative_style"]["instruction"] == "楼盘&户型信息 +新房开工"
    assert result["generation_prompt"] == "按开工现场写"
    assert '"contentTypeCode": "CT08"' in result["user_request"]


def test_build_mp_review_notes_direct_defaults_uses_owner_knowledge():
    from yuxi.content import mp_studio_direct as module

    employee = SimpleNamespace(
        name="李四",
        employee_code="E002",
        login_account="13900000001",
        gender="female",
        age=28,
        role="设计师",
        current_branch="",
        current_department="",
    )
    user = SimpleNamespace(uid="u2", username="李四", phone_number="13900000001", role="设计师", department_id=None)
    result = module.build_mp_review_notes_direct_defaults(
        employee,
        user,
        content_type_name="人设自荐",
        content_type_id="ct7",
        content_type_code="CT07",
        business_variables={"设计师": "张三", "项目经理": "王五"},
    )
    assert "viral_asset_id" not in result
    assert result["creative_style"] == {}
    assert "好评笔记知识库" in result["generation_prompt"]
    assert "业主角度" in result["generation_prompt"]
    assert '"设计师": "张三"' in result["user_request"] or "张三" in result["user_request"]
