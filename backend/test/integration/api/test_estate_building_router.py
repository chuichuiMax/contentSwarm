from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.asyncio


async def test_create_list_and_delete_estate_building(test_client, admin_headers):
    name = f"测试楼盘_{uuid.uuid4().hex[:6]}"
    code = f"L43{uuid.uuid4().hex[:8].upper()}"
    created = await test_client.post(
        "/api/estate-buildings",
        headers=admin_headers,
        json={
            "name": name,
            "code": code,
            "district": "岳麓区",
            "address": "测试路 1 号",
            "designUnits": 2,
            "buildingUnits": 3,
            "completedUnits": 4,
            "developer": "测试开发商",
        },
    )
    assert created.status_code == 200, created.text
    item = created.json()["building"]
    item_id = item["id"]
    assert item["name"] == name
    assert item["code"] == code
    assert item["district"] == "岳麓区"
    # 户数以 ERP project_informations 实时汇总；测试库无对应项目时为 0
    assert item["designUnits"] == 0
    assert item["buildingUnits"] == 0
    assert item["completedUnits"] == 0

    try:
        listed = await test_client.get(
            "/api/estate-buildings",
            headers=admin_headers,
            params={"keyword": name[2:6], "page": 1, "page_size": 20},
        )
        assert listed.status_code == 200, listed.text
        body = listed.json()
        assert item_id in [row["id"] for row in body["buildings"]]
        assert body.get("page") == 1
        assert body.get("has_more") is False

        detail = await test_client.get(f"/api/estate-buildings/{item_id}", headers=admin_headers)
        assert detail.status_code == 200, detail.text
        assert detail.json()["building"]["id"] == item_id

        patched = await test_client.patch(
            f"/api/estate-buildings/{item_id}",
            headers=admin_headers,
            json={"attr": "普通楼盘"},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["building"]["attr"] == "普通楼盘"

        key_again = await test_client.patch(
            f"/api/estate-buildings/{item_id}",
            headers=admin_headers,
            json={"attr": "重点楼盘"},
        )
        assert key_again.status_code == 200, key_again.text
        assert key_again.json()["building"]["attr"] == "重点楼盘"

        duplicate = await test_client.post(
            "/api/estate-buildings",
            headers=admin_headers,
            json={"name": name, "code": f"{code}X"},
        )
        assert duplicate.status_code == 409, duplicate.text
        assert duplicate.json()["detail"]["error"]["code"] == "ESTATE_BUILDING_NAME_EXISTS"
    finally:
        deleted = await test_client.delete(f"/api/estate-buildings/{item_id}", headers=admin_headers)
        assert deleted.status_code == 200, deleted.text
