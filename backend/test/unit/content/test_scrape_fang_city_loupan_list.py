from __future__ import annotations

import importlib.util
from pathlib import Path

_MODULE = Path(__file__).resolve().parents[3] / "scripts" / "scrape_fang_city_loupan_list.py"
_spec = importlib.util.spec_from_file_location("scrape_fang_city_loupan_list", _MODULE)
assert _spec and _spec.loader
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
parse_list_item = _mod.parse_list_item

SAMPLE = """
<li id="lp_2710202908">
 <div class="nlc_details">
  <div class="nlcd_name"><a href="https://cs.newhouse.fang.com/loupan/2710202908.htm">梅溪山境</a></div>
  <div class="house_type clearfix"><a href="#">四居</a>—125平米</div>
  <div class="relative_message clearfix">
   <div class="address"><a href="#">[岳麓] 地铁6号线象鼻窝站南行约200米</a></div>
   <div class="tel"><em></em><p>4001891621<span>转</span>656190</p></div>
  </div>
  <div class="fangyuan"><span class="inSale">在售</span><a>普通住宅</a><a>洋房</a></div>
  <div class="price_fix">
   <div class="nhouse_price"><span>12000</span><em>元/㎡(单价)</em></div>
   <p class="zj_price">150万元/套起(总价)</p>
  </div>
 </div>
</li>
"""


def test_parse_list_item_matches_example_shape():
    from bs4 import BeautifulSoup

    li = BeautifulSoup(SAMPLE, "html.parser").select_one("li")
    row = parse_list_item(li, city="长沙", site_root="https://cs.newhouse.fang.com")
    assert row
    assert row["city"] == "长沙"
    assert row["id"] == "2710202908"
    assert row["name"] == "梅溪山境"
    assert row["url"].endswith("/loupan/2710202908.htm")
    assert "四居" in row["layout"] and "125" in row["layout"]
    assert "岳麓" in row["address"]
    assert "4001891621" in row["phone"] and "656190" in row["phone"]
    assert "在售" in row["tags"] and "普通住宅" in row["tags"]
    assert "12000" in row["price"] and "150万元" in row["price"]
    assert row["promo"] == ""