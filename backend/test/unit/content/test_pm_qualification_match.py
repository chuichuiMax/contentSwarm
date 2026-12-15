from __future__ import annotations

from pathlib import Path

from yuxi.services.pm_qualification_match import branch_matches, parse_certificate_file, pick_employee


def test_parse_certificate_file():
    path = Path("长沙芙蓉店") / "长沙芙蓉店-木工-蒋文奇.jpg"
    name, branch = parse_certificate_file(path)
    assert name == "蒋文奇"
    assert branch == "长沙芙蓉店"


def test_pick_employee_uses_branch_when_name_duplicated():
    employees = [
        {"id": "1", "name": "张三", "current_branch": "长沙河西店"},
        {"id": "2", "name": "张三", "current_branch": "鸿扬家居/长沙芙蓉店"},
    ]
    picked = pick_employee(employees, name="张三", file_branch="长沙芙蓉店")
    assert picked and picked["id"] == "2"


def test_branch_matches_short_store_name():
    assert branch_matches("娄底鸿扬", "鸿扬家居/娄底店")
    assert not branch_matches("岳阳鸿扬", "长沙河西店")