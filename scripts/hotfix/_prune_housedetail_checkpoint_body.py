#!/usr/bin/env python3
"""在 api-dev 内执行：清理 _pipeline_housedetail_done.json 中应 mark-deleted 的 id。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from yuxi.services.fang_loupan_list_rules import loupan_skip_ids, prune_housedetail_done


def main() -> int:
    data_root = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/hunan-loupan-data")
    loupan_path = data_root / "hunan-loupan.json"
    checkpoint = data_root / "housedetail_by_city" / "_pipeline_housedetail_done.json"

    if not loupan_path.is_file():
        print(f"MISSING {loupan_path}")
        return 1
    if not checkpoint.is_file():
        print(f"MISSING {checkpoint} (done=0，无需清理)")
        return 0

    rows = json.loads(loupan_path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        print("INVALID hunan-loupan.json")
        return 1

    skip_ids = loupan_skip_ids(rows)
    done_list = json.loads(checkpoint.read_text(encoding="utf-8"))
    if not isinstance(done_list, list):
        print("INVALID checkpoint json")
        return 1

    done = {str(x) for x in done_list}
    before = len(done)
    done, pruned = prune_housedetail_done(done, skip_ids)
    after = len(done)

    print(f"mark-deleted 规则命中 id 数（名单）: {len(skip_ids)}")
    print(f"checkpoint 清理前: {before}")
    print(f"checkpoint 剔除: {pruned}")
    print(f"checkpoint 清理后: {after}")

    if pruned:
        checkpoint.write_text(
            json.dumps(sorted(done), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print("已写回 checkpoint")
    else:
        print("无变更，未写文件")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())