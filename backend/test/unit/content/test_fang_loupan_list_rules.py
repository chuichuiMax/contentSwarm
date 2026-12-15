from yuxi.services.fang_loupan_list_rules import (
    loupan_row_skips_detail_pipeline,
    loupan_skip_ids,
    prune_housedetail_done,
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


def test_loupan_skip_ids_matches_mark_deleted_rules():
    rows = [
        {"id": "1", "price": "价格待定", "name": "[2023]浏阳市075号"},
        {"id": "2", "price": "12000元/㎡", "name": "建发玖洲"},
        {"id": "3", "deleted": True, "price": "价格待定", "name": "某某府"},
    ]
    assert loupan_skip_ids(rows) == {"1", "3"}
    assert not loupan_row_skips_detail_pipeline(rows[1])


def test_prune_housedetail_done_removes_skip_ids():
    done = {"1", "2", "9"}
    skip = {"1", "3"}
    pruned, count = prune_housedetail_done(done, skip)
    assert count == 1
    assert pruned == {"2", "9"}