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
    assert item["designUnits"] == 2
    assert item["buildingUnits"] == 3
    assert item["completedUnits"] == 4

    try:
        listed = await test_client.get(
            "/api/estate-buildings",
            headers=admin_headers,
            params={"keyword": name[2:6]},
        )
        assert listed.status_code == 200, listed.text
        assert item_id in [row["id"] for row in listed.json()["buildings"]]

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
