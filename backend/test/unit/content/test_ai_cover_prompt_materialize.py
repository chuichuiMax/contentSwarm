from yuxi.content_cover.ai_cover_prompt import (
    AI_COVER_CATALOG_SAMPLE_P12_FORM,
    AI_COVER_CATALOG_SAMPLE_SUBTITLE,
    AI_COVER_CATALOG_SAMPLE_TITLE,
    ai_cover_prompt_body_for_catalog,
    job_selection_for_variant,
    materialize_ai_cover_prompt,
)


def test_materialize_replaces_catalog_samples_in_p16_body():
    catalog = ai_cover_prompt_body_for_catalog("p16")
    assert AI_COVER_CATALOG_SAMPLE_TITLE in catalog
    live = materialize_ai_cover_prompt(
        catalog,
        title="水电阶段，先盯紧隐蔽验收",
        subtitle="190㎡洋湖天序",
    )
    assert AI_COVER_CATALOG_SAMPLE_TITLE not in live
    assert AI_COVER_CATALOG_SAMPLE_SUBTITLE not in live
    assert "水电阶段，先盯紧隐蔽验收" in live
    assert "190㎡洋湖天序" in live


def test_materialize_replaces_catalog_p12_site_area_with_live_form():
    catalog = ai_cover_prompt_body_for_catalog("p12")
    assert AI_COVER_CATALOG_SAMPLE_P12_FORM["工地地址"] in catalog
    assert "245㎡意式轻奢实景" in catalog
    live = materialize_ai_cover_prompt(
        catalog,
        title="营销标题",
        subtitle="副标题",
        form_values={
            "所在区域": "芙蓉区",
            "楼盘信息": "桃李九章",
            "外框面积": "145",
            "设计风格": "雅致现代",
            "目标人群": "毛坯",
        },
    )
    assert AI_COVER_CATALOG_SAMPLE_P12_FORM["工地地址"] not in live
    assert "245㎡意式轻奢实景" not in live
    assert "第一行：芙蓉区 · 桃李九章" in live
    assert "第二行：145㎡雅致现代实景" in live
    assert "外框面积：145" in live
    assert "设计风格：雅致现代" in live
    assert "所在区域：芙蓉区" in live
    assert "目标人群：毛坯" in live


def test_materialize_is_noop_for_runtime_built_prompt():
    built = job_selection_for_variant(
        "p16",
        title="水电阶段，先盯紧隐蔽验收",
        subtitle="190㎡洋湖天序",
    ).prompt
    live = materialize_ai_cover_prompt(
        built,
        title="水电阶段，先盯紧隐蔽验收",
        subtitle="190㎡洋湖天序",
    )
    assert live == built
