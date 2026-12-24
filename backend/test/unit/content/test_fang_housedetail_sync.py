from __future__ import annotations

from yuxi.services.fang_housedetail_sync import (
    estate_update_from_housedetail,
    parse_district_address,
    price_per_sqm,
)


def test_parse_district_address_opens_with_short_name():
    district, address = parse_district_address("开福青竹湖路与栗塘路交汇处西南角")
    assert district == "开福区"
    assert "青竹湖路" in address


def test_price_from_unit_price_field():
    row = {"楼盘概况单价": "15000元/平方米", "参考价格": "价格待定"}
    assert price_per_sqm(row) == "15000"


def test_estate_update_maps_core_fields():
    row = {
        "id": "2710200128",
        "city": "长沙",
        "楼盘名称": "卓越·朗宋",
        "别名": "卓越朗宋二期",
        "开发商": "长沙市卓宸置业有限公司",
        "楼盘地址": "开福青竹湖路与栗塘路交汇处西南角",
        "销售状态": "在售",
        "装修状况": "毛坯",
        "楼盘概况单价": "",
        "参考价格": "价格待定",
        "总户数": "1114户",
        "物业公司": "金茂物业",
        "占地面积": "53790㎡",
        "开盘时间": "2024年12月开盘",
        "交房时间": "2026年12月交房",
    }
    payload = estate_update_from_housedetail(row)
    assert payload is not None
    assert payload["name"] == "卓越·朗宋"
    assert payload["attr"] == "现盘"
    assert payload["type"] == "毛坯"
    assert payload["price_per_sqm"] == "价格待定"
    assert "design_units" not in payload
    assert payload["detail_profile"]["landArea"] == "53790㎡"
    assert payload["detail_profile"]["openingTime"] == "2024年12月开盘"
    assert payload["detail_profile"]["deliveryTime"] == "2026年12月交房"


def test_empty_skeleton_returns_none():
    assert estate_update_from_housedetail({"楼盘名称": "占位", "开发商": "", "楼盘地址": ""}) is None