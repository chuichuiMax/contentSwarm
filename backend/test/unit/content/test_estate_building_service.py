from __future__ import annotations

import pytest
from pydantic import ValidationError

from yuxi.services.estate_building_service import (
    EstateBuildingCreate,
    _floor_plan_row_index,
    _row_payload,
    apply_estate_manager_to_profile,
    coerce_floor_plan_item,
    floor_plan_image_upload_target,
    floor_plan_rooms,
    floor_plan_unit,
    plan_upload_target,
)


def test_floor_plan_row_index_aliases_fp_prefix():
    plans = [{"id": "fp-1"}, {"id": "fp-2"}]
    assert _floor_plan_row_index(plans, "fp-2") == 1
    assert _floor_plan_row_index(plans, "2") == 1


def test_row_payload_requires_name_and_fills_defaults():
    with pytest.raises(ValidationError):
        EstateBuildingCreate(name="")

    data = _row_payload(
        EstateBuildingCreate(name=" 桃李九章 ", district="芙蓉区", designUnits=3),
        created_by="u1",
        item_id="b1",
    )
    assert data["id"] == "b1"
    assert data["name"] == "桃李九章"
    assert data["district"] == "芙蓉区"
    assert data["design_units"] == 3
    assert data["building_units"] == 3
    assert data["completed_units"] == 3
    assert data["developer"] == "长沙润湘置业开发有限公司"
    assert data["property_company"] == "暂无资料"
    assert data["code"].startswith("L43")
    assert data["created_by"] == "u1"
    assert data["attr"] == "重点楼盘"
    assert data["type"] == "毛坯"


def test_row_payload_keeps_explicit_units_and_code():
    data = _row_payload(
        EstateBuildingCreate(
            name="洋湖天序",
            code="L43019990001",
            designUnits=2,
            buildingUnits=4,
            completedUnits=6,
            propertyCompany="某某物业",
            developer="保利",
            attr="现盘",
            type="精装",
        ),
        created_by="u2",
    )
    assert data["code"] == "L43019990001"
    assert data["attr"] == "现盘"
    assert data["type"] == "精装"
    assert data["design_units"] == 2
    assert data["building_units"] == 4
    assert data["completed_units"] == 6
    assert data["property_company"] == "某某物业"
    assert data["developer"] == "保利"


def test_floor_plan_rooms_reads_layout_not_type_code():
    assert floor_plan_rooms("A3户型") == (0, "户型")
    assert floor_plan_rooms("三室两厅") == (3, "三居")
    assert floor_plan_rooms("三房两厅两卫") == (3, "三居")
    assert floor_plan_rooms("4居") == (4, "四居")
    unit = floor_plan_unit(index=1, title="A3户型", image="/public/estate-huxing/b1/01.jpg")
    assert unit["id"] == "fp-1"
    assert unit["label"] == "户型"
    assert unit["image"].endswith("/01.jpg")
    assert unit["title"] == "A3户型"


def test_apply_estate_manager_to_profile():
    merged = apply_estate_manager_to_profile({"foo": 1}, " 张三 ")
    assert merged["managerBusinessPlan2026"]["estateManager"] == "张三"
    assert merged["foo"] == 1
    cleared = apply_estate_manager_to_profile(
        {"managerBusinessPlan2026": {"estateManager": "旧名", "store": "长沙店"}}, ""
    )
    assert cleared["managerBusinessPlan2026"]["estateManager"] == ""
    assert cleared["managerBusinessPlan2026"]["store"] == "长沙店"


def test_coerce_floor_plan_item_from_form():
    row = coerce_floor_plan_item(
        {
            "id": "fp-test",
            "label": "四居",
            "area": "251",
            "image": "/public/estate-huxing/b1/a.jpg",
        }
    )
    assert row["id"] == "fp-test"
    assert row["label"] == "四居"
    assert row["rooms"] == 4
    assert "251" in row["area"]
    assert row["image"].endswith("a.jpg")


def test_coerce_floor_plan_item_infers_label_from_rooms():
    row = coerce_floor_plan_item(
        {
            "id": "fp-legacy",
            "label": "户型",
            "rooms": 2,
            "area": "236",
            "image": "/public/estate-huxing/b1/b.jpg",
        }
    )
    assert row["label"] == "二居"
    assert row["rooms"] == 2


def test_append_floor_plan_preserves_legacy_sibling_shape():
    """新增单条时服务端只校验新户型；历史无效 label 可原样保留在同列表。"""
    legacy = {"id": "fp-old", "label": "户型", "rooms": 0, "title": "A3户型", "image": "/x.jpg", "area": "100㎡"}
    new_row = coerce_floor_plan_item(
        {"id": "fp-new", "label": "二居", "area": "236", "image": "/y.jpg"}
    )
    merged = [legacy, new_row]
    assert merged[0]["label"] == "户型"
    assert merged[1]["label"] == "二居"


def test_floor_plan_image_upload_target():
    _, object_name, content_type = floor_plan_image_upload_target("bid-1", "户型.png")
    assert object_name.startswith("estate-huxing/bid-1/")
    assert object_name.endswith(".png")
    assert content_type == "image/png"


def test_plan_upload_accepts_office_files_and_images():
    name, object_name, content_type = plan_upload_target(r"C:\tmp\岭南府方案.PDF")
    assert name == "岭南府方案.PDF"
    assert object_name.startswith("estate-plans/")
    assert object_name.endswith(".pdf")
    assert content_type == "application/pdf"

    name_cad, _, ctype_cad = plan_upload_target("立面.dwg")
    assert name_cad == "立面.dwg"
    assert ctype_cad == "application/acad"

    name_img, object_img, ctype_img = plan_upload_target("cover.png")
    assert name_img == "cover.png"
    assert object_img.endswith(".png")
    assert ctype_img == "image/png"

    with pytest.raises(ValueError, match="Word、Excel、PDF、CAD"):
        plan_upload_target("virus.exe")
