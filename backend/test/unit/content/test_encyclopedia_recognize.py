import io

import pytest
from docx import Document
from PIL import Image
from pptx import Presentation

import fitz

from yuxi.services.encyclopedia_recognize_service import (
    _parse_early_stage_plan_share_parts,
    _resolve_outline_urls,
    sheets_from_bundle_plans,
    append_gallery_image_refs,
    encyclopedia_public_url,
    encyclopedia_gallery_outline,
    extract_document_text,
    gallery_image_content_type,
    normalize_outline,
    outline_from_titled_sheets,
    parse_outline_json,
    prepare_share_outline,
    render_encyclopedia_share_page,
    split_pdf_by_title,
    split_pdf_document,
    split_presentation_by_title,
)
from yuxi.storage.postgres.models_content import EncyclopediaFile


def test_encyclopedia_public_url_minio_mode(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("STORAGE_BACKEND", raising=False)
    monkeypatch.delenv("OSS_PUBLIC_BASE_URL", raising=False)
    assert encyclopedia_public_url("encyclopedia/g1/images/a.png") == "/public/encyclopedia/g1/images/a.png"


def test_encyclopedia_public_url_oss_mode(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STORAGE_BACKEND", "oss")
    monkeypatch.setenv("OSS_PUBLIC_BASE_URL", "https://hongyang01.oss-cn-beijing.aliyuncs.com")
    assert encyclopedia_public_url("encyclopedia/g1/images/a.png") == "/public/encyclopedia/g1/images/a.png"


def test_prepare_share_outline_keeps_selected_items():
    outline = prepare_share_outline(
        "品牌介绍",
        [{"title": "第1部分:工艺", "items": [{"title": "拆除", "content": "先拆非承重墙。"}]}],
    )
    assert outline["title"] == "品牌介绍"
    assert outline["parts"][0]["items"][0]["content"] == "先拆非承重墙。"


def test_prepare_share_outline_keeps_selected_sheet_image():
    url = "/public/encyclopedia/file-1/1.png"
    outline = prepare_share_outline("材料介绍", [], [{"title": "涂裱工材料", "url": url}])
    assert outline["parts"] == []
    assert outline["sheets"] == [{"title": "涂裱工材料", "url": url}]
    page = render_encyclopedia_share_page(outline)
    assert f'src="{url}"' in page
    assert "涂裱工材料" in page


def test_prepare_share_outline_keeps_gallery_images():
    url = "/public/encyclopedia/gallery-1/images/room.jpg"
    outline = prepare_share_outline("测试图库", [], [{"title": "200x150 (1).jpg", "url": url, "kind": "image"}])
    assert outline["sheets"] == [{"title": "200x150 (1).jpg", "url": url, "kind": "image"}]


def test_sheets_from_bundle_plans_matches_early_stage_labels():
    parts = [
        {
            "title": "前期产品",
            "items": [{"title": "前期产品", "content": "楼盘：保利天瑞\n文件：客户画像\n文件：整体产品方案"}],
        }
    ]
    estate, labels = _parse_early_stage_plan_share_parts(parts)
    assert estate == "保利天瑞"
    assert labels == ["客户画像", "整体产品方案"]
    rows = sheets_from_bundle_plans(
        [
            {
                "estate": "保利天瑞",
                "remark": "客户画像",
                "productType": "客户画像描摹",
                "files": [{"url": "/public/estate-plans/a.jpg", "kind": "image"}],
            },
            {
                "estate": "保利天瑞",
                "productType": "整体产品方案",
                "fileUrl": "/public/estate-plans/b.jpg",
                "files": [{"url": "/public/estate-plans/b.jpg", "kind": "image"}],
            },
        ],
        estate,
        labels,
    )
    assert len(rows) == 2
    assert {row["url"] for row in rows} == {
        "/public/estate-plans/a.jpg",
        "/public/estate-plans/b.jpg",
    }


def test_prepare_share_outline_keeps_estate_plan_image_with_parts():
    url = "/public/estate-plans/abc123.webp"
    parts = [
        {
            "title": "前期产品",
            "items": [{"title": "竞品分析", "content": "楼盘：保利天瑞\n文件：竞品分析"}],
        }
    ]
    outline = prepare_share_outline(
        "保利天瑞前期产品",
        parts,
        [{"title": "竞品分析", "url": url, "kind": "image"}],
    )
    assert outline["sheets"] == [{"title": "竞品分析", "url": url, "kind": "image"}]
    assert outline["parts"][0]["title"] == "前期产品"


def test_prepare_share_outline_accepts_unit_gallery_video_and_pdf():
    from yuxi.services.encyclopedia_recognize_service import prepare_share_outline, render_encyclopedia_share_page

    video = "/public/videos/estate-unit-gallery/clip.mp4"
    pdf = "/public/files/estate-unit-gallery/plan.pdf"
    outline = prepare_share_outline(
        "户型分享",
        [],
        [{"title": "漫游", "url": video, "kind": "video"}, {"title": "方案", "url": pdf, "kind": "pdf"}],
    )
    assert len(outline["sheets"]) == 2
    page = render_encyclopedia_share_page({"title": "户型分享", "parts": [], "sheets": outline["sheets"]})
    assert video in page and pdf in page


def test_prepare_share_outline_keeps_gallery_video_and_pdf():
    video = "/public/encyclopedia/gallery-1/videos/demo.mp4"
    pdf = "/public/encyclopedia/gallery-1/files/manual.pdf"
    outline = prepare_share_outline(
        "素材库",
        [],
        [
            {"title": "样片", "url": video, "kind": "video"},
            {"title": "手册", "url": pdf, "kind": "pdf"},
        ],
    )
    assert outline["sheets"][0]["kind"] == "video"
    assert outline["sheets"][1]["kind"] == "pdf"
    page = render_encyclopedia_share_page({"title": "素材库", "parts": [], "sheets": outline["sheets"]})
    assert "<video" in page and video in page
    assert "<iframe" in page and pdf in page


def test_prepare_share_outline_accepts_http_link_sheet():
    outline = prepare_share_outline("户型链接", [], [{"title": "参考", "url": "https://www.example.com/page"}])
    assert outline["sheets"][0]["url"] == "https://www.example.com/page"


def test_prepare_share_outline_drops_external_sheet_url():
    try:
        prepare_share_outline("材料介绍", [], [{"title": "涂裱工材料", "url": "https://example.com/a.png"}])
    except ValueError as exc:
        assert "请选择要分享的条目" in str(exc)
        return
    raise AssertionError("expected ValueError")


def test_prepare_share_outline_rejects_empty_selection():
    try:
        prepare_share_outline("品牌介绍", [])
    except ValueError as exc:
        assert "请选择要分享的条目" in str(exc)
        return
    raise AssertionError("expected ValueError")


def test_render_share_page_shows_content_and_escapes_html():
    page = render_encyclopedia_share_page(
        {
            "title": "品牌<script>",
            "parts": [{"title": "第1部分", "items": [{"title": "拆除", "content": "先拆非承重墙。"}]}],
            "sharer": {"name": "张三", "role": "家装顾问", "phone": "13510874227"},
        }
    )
    assert "拆除" in page
    assert "先拆非承重墙。" in page
    assert "家装顾问" in page
    assert "张三" in page
    assert 'href="tel:13510874227"' in page
    assert "拨打" in page
    assert "品牌&lt;script&gt;" in page
    assert "<script>" not in page


def test_extract_docx_paragraphs():
    document = Document()
    document.add_paragraph("拆除工程施工工艺规范")
    document.add_paragraph("砌筑工程施工工艺规范")
    buffer = io.BytesIO()
    document.save(buffer)

    text = extract_document_text("品牌介绍.docx", buffer.getvalue())

    assert "拆除工程施工工艺规范" in text
    assert "砌筑工程施工工艺规范" in text


def test_normalize_outline_keeps_brand_and_product():
    outline = normalize_outline(
        {
            "title": "材料",
            "parts": [
                {
                    "title": "第1部分:涂裱工材料",
                    "groups": [
                        {
                            "title": "瑞士西卡",
                            "content": "百年品牌",
                            "items": [
                                {"title": "加固剂", "content": "界面增强"},
                                {"title": " ", "content": ""},
                            ],
                        }
                    ],
                }
            ],
        },
        "材料",
    )
    group = outline["parts"][0]["groups"][0]
    assert group["title"] == "瑞士西卡"
    assert group["content"] == "百年品牌"
    assert group["items"] == [{"title": "加固剂", "content": "界面增强"}]
    assert "items" not in outline["parts"][0]


def test_prepare_share_outline_keeps_brand_group():
    outline = prepare_share_outline(
        "材料",
        [
            {
                "title": "第1部分:涂裱工材料",
                "groups": [{"title": "瑞士西卡", "content": "百年品牌", "items": [{"title": "加固剂", "content": "界面增强"}]}],
            }
        ],
    )
    assert outline["parts"][0]["groups"][0]["items"][0]["title"] == "加固剂"


def test_render_share_page_shows_brand_and_product():
    page = render_encyclopedia_share_page(
        {
            "title": "材料",
            "parts": [
                {
                    "title": "第1部分:涂裱工材料",
                    "groups": [
                        {
                            "title": "瑞士西卡",
                            "content": "百年品牌",
                            "items": [{"title": "加固剂", "content": "界面增强"}],
                        }
                    ],
                }
            ],
        }
    )
    assert "瑞士西卡" in page
    assert "加固剂" in page
    assert "百年品牌" in page


def test_normalize_outline_keeps_parts_and_drops_empty_items():
    outline = normalize_outline(
        {
            "title": " 品牌介绍 ",
            "parts": [
                {
                    "title": "第1部分:鸿扬建筑工程工艺规范",
                    "items": [
                        {"title": "拆除工程施工工艺规范", "content": "先拆非承重墙。"},
                        {"title": "  ", "content": ""},
                    ],
                },
                {"title": "空部分", "items": []},
            ],
        },
        "未命名",
    )

    assert outline["title"] == "品牌介绍"
    assert len(outline["parts"]) == 1
    assert outline["parts"][0]["items"][0]["content"] == "先拆非承重墙。"


def test_parse_outline_json_reads_fenced_payload():
    outline = parse_outline_json(
        '```json\n{"title":"工艺","parts":[{"title":"第1部分:施工","items":[{"title":"防水","content":"闭水试验"}]}]}\n```',
        "工艺",
    )
    assert outline["parts"][0]["items"][0]["title"] == "防水"


def test_saved_file_dict_keeps_outline():
    item = EncyclopediaFile(
        id="ef-1",
        name="品牌介绍",
        file_type="word",
        source_name="品牌介绍.docx",
        uploader="张三",
        outline={"title": "品牌介绍", "parts": [{"title": "第1部分:工艺", "items": []}]},
        created_by="u1",
    )

    data = item.to_dict()

    assert data["id"] == "ef-1"
    assert data["name"] == "品牌介绍"
    assert data["type"] == "word"
    assert data["outline"]["parts"][0]["title"] == "第1部分:工艺"


def test_split_pdf_by_title_crops_each_red_heading():
    document = fitz.open()
    page = document.new_page(width=1000, height=420)
    red = (0.72, 0.11, 0.13)
    page.draw_rect(fitz.Rect(40, 36, 470, 60), fill=red, color=red)
    page.insert_text((52, 54), "涂裱工材料", fontsize=14, fontname="china-s", color=(1, 1, 1))
    page.draw_rect(fitz.Rect(520, 180, 960, 204), fill=red, color=red)
    page.insert_text((532, 198), "水电、防水材料", fontsize=14, fontname="china-s", color=(1, 1, 1))
    payload = document.tobytes()
    document.close()

    sheets = split_pdf_by_title(payload)

    assert [sheet["title"] for sheet in sheets] == ["涂裱工材料", "水电、防水材料"]
    assert sheets[0]["data"].startswith(b"\x89PNG")
    assert sheets[1]["data"].startswith(b"\x89PNG")


def test_split_pptx_pairs_each_slide_title_with_an_image():
    from pptx.util import Inches

    presentation = Presentation()
    image = io.BytesIO()
    Image.new("RGB", (60, 30), (180, 30, 30)).save(image, format="PNG")
    for title in ("涂裱工材料", "水电、防水材料"):
        slide = presentation.slides.add_slide(presentation.slide_layouts[0])
        slide.shapes.title.text = title
        image.seek(0)
        slide.shapes.add_picture(image, Inches(1), Inches(2), Inches(2), Inches(1))
    payload = io.BytesIO()
    presentation.save(payload)

    sheets = split_presentation_by_title("材料介绍.pptx", payload.getvalue())

    assert [sheet["title"] for sheet in sheets] == ["涂裱工材料", "水电、防水材料"]
    assert all(sheet["data"].startswith(b"\x89PNG") for sheet in sheets)
    assert all("content" not in sheet for sheet in sheets)


def test_untitled_pdf_page_splits_on_vertical_line():
    document = fitz.open()
    page = document.new_page(width=800, height=420)
    page.draw_line(fitz.Point(400, 16), fitz.Point(400, 400), color=(0.35, 0.35, 0.35), width=1.5)
    page.insert_text((48, 48), "鸿扬家装", fontsize=22, fontname="china-s", color=(0.6, 0.1, 0.1))
    page.insert_text((460, 48), "专注高标准家装30年", fontsize=18, fontname="china-s", color=(0.4, 0.3, 0.1))
    payload = document.tobytes()
    document.close()

    sheets = split_pdf_document(payload)

    assert [sheet["title"] for sheet in sheets] == ["鸿扬家装", "专注高标准家装30年"]
    assert all(sheet["data"].startswith(b"\x89PNG") for sheet in sheets)
    left = Image.open(io.BytesIO(sheets[0]["data"]))
    right = Image.open(io.BytesIO(sheets[1]["data"]))
    assert left.width < 700
    assert right.width < 700
    assert left.width > 200
    assert right.width > 200


def test_untitled_pdf_page_without_line_stays_one_image():
    document = fitz.open()
    page = document.new_page(width=800, height=420)
    page.insert_text((48, 48), "没有分割线", fontsize=18, fontname="china-s")
    payload = document.tobytes()
    document.close()

    sheets = split_pdf_document(payload)

    assert [sheet["title"] for sheet in sheets] == ["没有分割线"]


def test_pptx_vertical_line_splits_slide_into_two_images():
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(4), Inches(0.6)).text_frame.text = "鸿扬家装"
    slide.shapes.add_textbox(Inches(7.2), Inches(0.4), Inches(5), Inches(0.6)).text_frame.text = "专注高标准家装30年"
    slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        int(presentation.slide_width / 2) - int(Inches(0.02)),
        Inches(0.2),
        Inches(0.03),
        Inches(6.8),
    )
    payload = io.BytesIO()
    presentation.save(payload)

    sheets = split_presentation_by_title("品牌.pptx", payload.getvalue())

    assert [sheet["title"] for sheet in sheets] == ["鸿扬家装", "专注高标准家装30年"]
    assert all(sheet["data"].startswith(b"\x89PNG") for sheet in sheets)


def test_prepare_share_accepts_user_upload_image_urls():
    outline = prepare_share_outline(
        "户型平面图",
        [],
        [{"title": "客厅", "url": "/public/images/u1/room.jpg"}],
    )
    assert outline["sheets"] == [{"title": "客厅", "url": "/public/images/u1/room.jpg"}]


def test_pdf_outline_keeps_titles_and_drops_paragraphs():
    outline = outline_from_titled_sheets(
        "材料介绍",
        [{"title": "涂裱工材料", "url": "/public/encyclopedia/file-1/1.png"}],
    )
    assert outline["title"] == "材料介绍"
    assert outline["parts"] == []
    assert outline["sheets"] == [{"title": "涂裱工材料", "url": "/public/encyclopedia/file-1/1.png"}]


def test_pdf_outline_requires_a_titled_image():
    try:
        outline_from_titled_sheets("材料介绍", [])
    except ValueError as exc:
        assert "红色标题" in str(exc)
        return
    raise AssertionError("expected ValueError")


def test_gallery_outline_keeps_name_and_description():
    outline = encyclopedia_gallery_outline("春季新品素材", "说明图库收纳的图片范围")
    assert outline == {"title": "春季新品素材", "description": "说明图库收纳的图片范围", "images": []}


def test_gallery_outline_requires_a_name():
    try:
        encyclopedia_gallery_outline("  ", "说明")
    except ValueError as exc:
        assert "图库名称" in str(exc)
        return
    raise AssertionError("expected ValueError")


def test_gallery_accepts_image_suffix_and_caps_at_fifty():
    assert gallery_image_content_type("客厅.PNG") == "image/png"
    try:
        gallery_image_content_type("说明.pdf")
    except ValueError as exc:
        assert "PNG" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_parse_gallery_upload_supports_documents_and_video():
    from yuxi.services.encyclopedia_recognize_service import parse_gallery_upload

    assert parse_gallery_upload("手册.pdf")[0] == "pdf"
    assert parse_gallery_upload("清单.xlsx")[0] == "excel"
    assert parse_gallery_upload("路演.pptx")[0] == "ppt"
    assert parse_gallery_upload("平面.dwg")[0] == "cad"
    assert parse_gallery_upload("导出.dxf")[0] == "cad"
    assert parse_gallery_upload("介绍.mp4")[0] == "video"
    outline = encyclopedia_gallery_outline("春季新品", "")
    outline["images"] = [{"name": f"{index}.png", "url": f"/public/{index}.png"} for index in range(49)]
    merged = append_gallery_image_refs(outline, [{"name": "50.png", "url": "/public/50.png"}])
    assert len(merged["images"]) == 50
    try:
        append_gallery_image_refs(merged, [{"name": "51.png", "url": "/public/51.png"}])
    except ValueError as exc:
        assert "50" in str(exc)
        return
    raise AssertionError("expected ValueError")


def test_extract_rejects_image():
    try:
        extract_document_text("现场.jpg", b"not-an-image-body")
    except ValueError as exc:
        assert "图片和视频" in str(exc)
        return
    raise AssertionError("expected ValueError")


@pytest.mark.asyncio
async def test_resolve_outline_urls_rewrites_share_sheets(monkeypatch: pytest.MonkeyPatch):
    async def fake_view(url: str) -> str:
        return f"https://signed.example/view?src={url}"

    monkeypatch.setattr(
        "yuxi.services.encyclopedia_recognize_service.encyclopedia_view_url",
        fake_view,
    )
    resolved = await _resolve_outline_urls(
        {
            "sheets": [
                {
                    "title": "图1",
                    "url": "https://hongyang01.oss-cn-beijing.aliyuncs.com/encyclopedia/g1/images/a.jpg",
                }
            ],
        }
    )
    assert resolved["sheets"][0]["url"].startswith("https://signed.example/view?src=")
