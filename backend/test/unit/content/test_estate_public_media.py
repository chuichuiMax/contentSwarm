from yuxi.services.estate_public_media import (
    prepare_unit_gallery_images_for_mp,
    unit_gallery_mp_stored_url,
)


def test_unit_gallery_mp_stored_url_keeps_relative_public_path():
    assert (
        unit_gallery_mp_stored_url("/public/images/estate-unit-gallery/a.jpg")
        == "/public/images/estate-unit-gallery/a.jpg"
    )


def test_unit_gallery_mp_stored_url_strips_site_origin():
    assert (
        unit_gallery_mp_stored_url("https://ai.hi-run.net/public/images/estate-unit-gallery/a.jpg?x=1")
        == "/public/images/estate-unit-gallery/a.jpg"
    )


def test_prepare_unit_gallery_images_for_mp_returns_shareable_effect_image_url():
    rows = prepare_unit_gallery_images_for_mp(
        [
            {
                "id": "ugi-1",
                "materialType": "效果图",
                "mediaType": "image",
                "url": "https://ai.hi-run.net/public/images/estate-unit-gallery/客厅1.jpg",
            }
        ],
        "https://ai.hi-run.net",
    )
    assert rows[0]["url"] == "/public/images/estate-unit-gallery/客厅1.jpg"
    assert rows[0]["materialType"] == "效果图"
