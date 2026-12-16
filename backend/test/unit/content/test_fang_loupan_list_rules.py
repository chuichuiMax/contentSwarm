from yuxi.services.fang_loupan_list_rules import (
    should_exclude_pure_commercial_tags,
    should_mark_deleted,
)


def test_should_mark_deleted_land_parcel():
    assert should_mark_deleted(price="价格待定", name="[2023]浏阳市075号")


def test_should_mark_deleted_quoted_address():
    assert should_mark_deleted(price="价格待定", name="「香府路东侧，长康路以北」")


def test_should_not_mark_when_price_known():
    assert not should_mark_deleted(price="12000元/㎡", name="[2023]浏阳市075号")


def test_exclude_pure_commercial_only():
    assert should_exclude_pure_commercial_tags("在售 写字楼")
    assert not should_exclude_pure_commercial_tags("在售 普通住宅 商用公寓")