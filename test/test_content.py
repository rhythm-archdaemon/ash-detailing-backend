import pytest
from django.test import override_settings

from apps.gallery.youtube import youtube_id

from .conftest import png

SHORT = "https://www.youtube.com/shorts/dQw4w9WgXcQ"
GALLERY, TOOLS, DIY = "/api/gallery/", "/api/tools/", "/api/diy/"


@pytest.mark.parametrize(
    "url",
    [SHORT, "https://youtu.be/dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=5s",
     "https://m.youtube.com/embed/dQw4w9WgXcQ"],
)
def test_youtube_links_are_recognised(url):
    assert youtube_id(url) == "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    ["", "https://vimeo.com/123", "https://youtube.com/watch?v=short", "javascript:alert(1)",
     "https://evil.com/youtube.com/watch?v=dQw4w9WgXcQ"],
)
def test_other_links_are_refused(url):
    assert youtube_id(url) is None


# -- Gallery ---------------------------------------------------------------------


def test_groups_can_be_images_only_or_mixed(staff_client):
    images_only = staff_client.post(
        GALLERY + "manage/groups/", {"name": "Finished looks", "accepts": "IMAGES"}, format="json"
    ).json()["id"]
    mixed = staff_client.post(GALLERY + "manage/groups/", {"name": "Hands-on detail"}, format="json").json()["id"]

    video = {"media_type": "VIDEO", "title": "Foam", "video_url": SHORT, "groups": [mixed]}
    created = staff_client.post(GALLERY + "manage/items/", video, format="json")
    assert created.status_code == 201 and created.json()["embed_url"].endswith("dQw4w9WgXcQ")

    refused = staff_client.post(GALLERY + "manage/items/", {**video, "groups": [images_only]}, format="json")
    assert refused.status_code == 400 and "groups" in refused.json()


def test_images_need_a_file_and_videos_need_a_youtube_link(staff_client):
    assert staff_client.post(GALLERY + "manage/items/", {"media_type": "IMAGE"}, format="json").status_code == 400
    bad = {"media_type": "VIDEO", "video_url": "https://vimeo.com/1"}
    assert staff_client.post(GALLERY + "manage/items/", bad, format="json").status_code == 400


def test_public_gallery_filters_by_type_and_group(public_client, staff_client, tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        group = staff_client.post(GALLERY + "manage/groups/", {"name": "Wash"}, format="json").json()["id"]
        staff_client.post(
            GALLERY + "manage/items/",
            {"media_type": "IMAGE", "title": "Shine", "image": png(), "groups": [group]},
            format="multipart",
        )
        staff_client.post(
            GALLERY + "manage/items/",
            {"media_type": "VIDEO", "title": "Foam", "video_url": SHORT, "groups": [group]},
            format="json",
        )
        staff_client.post(GALLERY + "manage/items/", {"media_type": "VIDEO", "video_url": SHORT}, format="json")

    def count(**params):
        return public_client.get(GALLERY + "items/", params).json()["count"]

    assert count() == 3 and count(media_type="VIDEO") == 2 and count(media_type="IMAGE") == 1
    assert count(group=group) == 2 and count(group=group, media_type="VIDEO") == 1
    groups = public_client.get(GALLERY + "groups/").json()
    assert (groups[0]["image_count"], groups[0]["video_count"]) == (1, 1)


# -- Tools -----------------------------------------------------------------------


def make_tool(staff_client, **extra):
    body = {"name": "Foam cannon", "rating": "4.5", **extra}
    return staff_client.post(TOOLS + "manage/tools/", body, format="json")


def test_tool_with_buy_links_and_a_gif(public_client, staff_client, tmp_path):
    links = [{"label": "Amazon", "url": "https://amazon.example/foam"}]
    created = make_tool(staff_client, links=links)
    assert created.status_code == 201 and created.json()["links"][0]["label"] == "Amazon"
    make_tool(staff_client, name="Cheap sponge", rating="2.0")
    assert [t["name"] for t in public_client.get(TOOLS, {"min_rating": 4}).json()] == ["Foam cannon"]

    with override_settings(MEDIA_ROOT=tmp_path):
        upload = {"tool": created.json()["id"], "image": png("demo.gif"), "alt_text": "Foaming a car"}
        image = staff_client.post(TOOLS + "manage/images/", upload, format="multipart")
    assert image.status_code == 201 and image.json()["is_gif"] is True


# -- DIY guides and comments -------------------------------------------------------


def guide_body(vehicle=None, **extra):
    return {
        "title": "Interior basics", "vehicle_type": vehicle, "is_published": True,
        "steps": [
            {"title": "Vacuum", "points": ["Seats", " ", "Mats"],
             "tools": [{"tool": extra.pop("tool"), "usage": "Blow dust out of vents"}]},
            {"title": "Wipe", "video_url": SHORT},
        ],
        **extra,
    }


def test_guides_have_steps_tools_and_a_vehicle_filter(public_client, staff_client, suv, car):
    tool = make_tool(staff_client).json()["id"]
    created = staff_client.post(DIY + "manage/guides/", guide_body(suv.pk, tool=tool), format="json")
    assert created.status_code == 201, created.content
    data = created.json()
    assert [s["title"] for s in data["steps"]] == ["Vacuum", "Wipe"]
    assert data["steps"][0]["points"] == ["Seats", "Mats"]
    assert data["steps"][0]["tools"][0]["usage"] == "Blow dust out of vents"
    assert data["steps"][1]["embed_url"].endswith("dQw4w9WgXcQ")

    staff_client.post(DIY + "manage/guides/", guide_body(None, title="Any vehicle", tool=tool), format="json")
    titles = lambda **p: sorted(g["title"] for g in public_client.get(DIY + "guides/", p).json())  # noqa: E731
    assert titles(vehicle_type=suv.pk) == ["Any vehicle", "Interior basics"]
    assert titles(vehicle_type=car.pk) == ["Any vehicle"]  # SUV-only guide is hidden
    assert titles(tool=tool) == ["Any vehicle", "Interior basics"]
    detail = public_client.get(f"{DIY}guides/{data['id']}/").json()
    assert detail["steps"][0]["tools"][0]["tool"]["name"] == "Foam cannon"


def test_a_guide_needs_steps_before_it_can_be_published(staff_client):
    response = staff_client.post(DIY + "manage/guides/", {"title": "Empty", "is_published": True}, format="json")
    assert response.status_code == 400 and "is_published" in response.json()


def test_member_comments_wait_for_approval(public_client, member_client, staff_client):
    tool = make_tool(staff_client).json()["id"]
    guide = staff_client.post(DIY + "manage/guides/", guide_body(None, tool=tool), format="json").json()["id"]
    url = f"{DIY}guides/{guide}/comments/"

    assert public_client.post(url, {"body": "Great guide"}, format="json").status_code == 403
    posted = member_client.post(url, {"body": "Great guide"}, format="json")
    assert posted.status_code == 201 and posted.json()["status"] == "PENDING"
    assert public_client.get(url).json() == []  # hidden until approved

    patch = staff_client.patch(f"{DIY}manage/comments/{posted.json()['id']}/", {"status": "APPROVED"}, format="json")
    assert patch.status_code == 200
    assert [c["body"] for c in public_client.get(url).json()] == ["Great guide"]