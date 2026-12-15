from yuxi.services.admin_platform_bundle_service import _merge_rows, merge_bundle_payload


def test_merge_rows_keeps_rows_added_on_either_side():
    current = [{"id": 2, "buildingId": "b", "doorNo": "1202", "customerName": "铜锤"}]
    incoming = [{"id": 3, "buildingId": "b", "doorNo": "1203", "customerName": "哈哈锤"}]

    merged = _merge_rows(current, incoming)

    assert [row["id"] for row in merged] == [3, 2]


def test_merge_rows_drops_blank_id_when_the_same_door_has_an_id():
    current = [{"id": None, "buildingId": "b", "doorNo": "1202", "customerName": "铜锤"}]
    incoming = [{"id": 2, "buildingId": "b", "doorNo": "1202", "customerName": "铜锤"}]

    merged = _merge_rows(current, incoming)

    assert [row["id"] for row in merged] == [2]


def test_deleted_sweep_stays_deleted_when_the_other_side_still_has_it():
    current = {
        "buildingSweeps": [
            {"id": "sweep-fede4cb1-1201", "buildingId": "b", "doorNo": "1201", "customerName": "铁锤"},
            {"id": 2, "buildingId": "b", "doorNo": "1202", "customerName": "铜锤"},
        ]
    }
    incoming = {
        "buildingSweeps": [{"id": 2, "buildingId": "b", "doorNo": "1202", "customerName": "铜锤"}],
        "deletedRowIds": {"buildingSweeps": ["sweep-fede4cb1-1201"]},
    }

    merged = merge_bundle_payload(current, incoming)

    assert [row["id"] for row in merged["buildingSweeps"]] == [2]
    assert merged["deletedRowIds"]["buildingSweeps"] == ["sweep-fede4cb1-1201"]


def test_deleted_sweep_is_not_restored_by_a_later_push():
    current = {
        "buildingSweeps": [{"id": 2, "buildingId": "b", "doorNo": "1202"}],
        "deletedRowIds": {"buildingSweeps": ["sweep-fede4cb1-1201"]},
    }
    incoming = {
        "buildingSweeps": [
            {"id": "sweep-fede4cb1-1201", "buildingId": "b", "doorNo": "1201"},
            {"id": 2, "buildingId": "b", "doorNo": "1202"},
        ]
    }

    merged = merge_bundle_payload(current, incoming)

    assert [row["id"] for row in merged["buildingSweeps"]] == [2]


def test_pc_plans_replace_the_shared_list():
    current = {"plans": [{"id": 1, "estate": "洋湖天序"}, {"id": 9, "estate": "中铁·岭南府"}]}
    incoming = {"plans": [{"id": 9, "estate": "中铁·岭南府", "fileName": "岭南府方案"}]}

    merged = merge_bundle_payload(current, incoming)

    assert merged["plans"] == incoming["plans"]


def test_ignored_plans_keep_the_pc_list():
    current = {"plans": [{"id": 9, "estate": "中铁·岭南府"}]}
    incoming = {"buildingSweeps": [{"id": 3, "doorNo": "1203"}]}

    merged = merge_bundle_payload(current, incoming)

    assert merged["plans"] == current["plans"]
    assert [row["id"] for row in merged["buildingSweeps"]] == [3]
