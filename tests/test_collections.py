import pytest

from dotrys import collections
from dotrys.config import Config
from dotrys.media import probe

URL = "https://www.tiktok.com/shortdrama/episode/7720847348070519826/1"
DRAMA = "7720847348070519826"


def test_shortdrama_url_recognition():
    assert collections.drama_id(URL) == DRAMA
    assert collections.drama_id(URL + "?lang=en") == DRAMA
    assert collections.drama_id(f"https://www.tiktok.com/shortdrama/{DRAMA}") == DRAMA
    assert collections.drama_id("https://www.tiktok.com/@someone/video/1") is None
    assert collections.drama_id("https://example.com/shortdrama/episode/1/1") is None


def test_episode_links_are_normalized_and_bounded():
    page = (
        f'"url":"https:\\/\\/www.tiktok.com\\/shortdrama\\/episode\\/{DRAMA}\\/2"'
        f'"url":"https:\\u002F\\u002Fwww.tiktok.com\\u002Fshortdrama\\u002Fepisode\\u002F{DRAMA}\\u002F3"'
        f'"url":"/shortdrama/episode/{DRAMA}/999"'
        '"url":"/shortdrama/episode/1111111111111111111/4"'
    )
    assert collections.episode_numbers(page, DRAMA) == [2, 3]


@pytest.mark.parametrize("field", collections.COUNT_FIELDS)
def test_declared_episode_count(field):
    assert collections.declared_count(f'{{"{field}": 12}}') == 12
    assert collections.declared_count(f'{{"{field}": 9999}}') is None


def test_resolve_builds_full_collection_from_count(tmp_path, monkeypatch):
    monkeypatch.setattr(collections, "validate_public_url", lambda url, allow: url)
    monkeypatch.setattr(collections, "fetch_episode_list", lambda drama, config: (_ for _ in ()).throw(ValueError("no api")))
    page = '{"episodeCount":3,"cover":"https:\\/\\/example.com\\/art.jpg"}'
    result = collections.resolve_shortdrama(
        URL, Config(tmp_path, tmp_path), fetch_html=lambda url, config: page
    )
    collection = result["collection"]
    assert collection["episode_count"] == 3
    assert [entry["index"] for entry in collection["entries"]] == [1, 2, 3]
    assert collection["entries"][1]["url"].endswith(f"/{DRAMA}/2")
    assert collection["message"] is None


def test_resolve_uses_tiktok_episode_api(tmp_path, monkeypatch):
    monkeypatch.setattr(collections, "validate_public_url", lambda url, allow: url)
    monkeypatch.setattr(
        collections,
        "fetch_episode_list",
        lambda drama, config: {"numbers": [1, 2, 3], "episode_count": 3, "title": "A real drama"},
    )
    result = collections.resolve_shortdrama(URL, Config(tmp_path, tmp_path))
    assert result["title"] == "A real drama"
    assert [entry["index"] for entry in result["collection"]["entries"]] == [1, 2, 3]


def test_fetch_episode_list_follows_the_cursor(tmp_path):
    pages = {
        0: {"statusCode": 0, "cursor": 24, "hasMore": True, "totalEpisodeCount": "3",
            "itemList": [
                {"id": f"70000000000000000{number:02d}", "author": {"uniqueId": "creator"},
                 "dramaInfo": {"dramaName": "Drama", "DramaVideoData": {"EpisodeNumber": number}}}
                for number in (1, 2)
            ]},
        24: {"statusCode": 0, "cursor": 48, "hasMore": False, "totalEpisodeCount": "3",
             "itemList": [{"id": "7000000000000000003", "author": {"uniqueId": "creator"},
                           "dramaInfo": {"DramaVideoData": {"EpisodeNumber": "3"}}}]},
    }
    result = collections.fetch_episode_list(
        DRAMA, Config(tmp_path, tmp_path), fetch_json=lambda cursor: pages[cursor]
    )
    assert result["numbers"] == [1, 2, 3]
    assert result["episode_count"] == 3
    assert result["title"] == "Drama"
    assert result["items"][3] == "https://www.tiktok.com/@creator/video/7000000000000000003"
    assert set(result["items"]) == {1, 2, 3}


def test_fetch_episode_list_rejects_empty_or_failed_pages(tmp_path):
    with pytest.raises(ValueError, match="no episodes"):
        collections.fetch_episode_list(
            DRAMA, Config(tmp_path, tmp_path),
            fetch_json=lambda cursor: {"statusCode": 0, "itemList": [], "hasMore": False},
        )
    with pytest.raises(ValueError, match="did not return"):
        collections.fetch_episode_list(
            DRAMA, Config(tmp_path, tmp_path),
            fetch_json=lambda cursor: {"statusCode": 10001, "itemList": [], "hasMore": False},
        )


def test_login_wall_is_explained_without_inventing_episodes(tmp_path, monkeypatch):
    monkeypatch.setattr(collections, "validate_public_url", lambda url, allow: url)
    monkeypatch.setattr(collections, "fetch_episode_list", lambda drama, config: (_ for _ in ()).throw(ValueError("no api")))
    result = collections.resolve_shortdrama(
        URL, Config(tmp_path, tmp_path), fetch_html=lambda url, config: "<html>Log in to watch</html>"
    )
    collection = result["collection"]
    assert collection["entries"] == []
    assert "COOKIE" in collection["message"].upper()


def test_probe_routes_shortdrama_before_engine_selection(tmp_path, monkeypatch):
    monkeypatch.setattr("dotrys.media.validate_public_url", lambda url, allow: url)
    monkeypatch.setattr(collections, "validate_public_url", lambda url, allow: url)
    monkeypatch.setattr(collections, "fetch_episode_list", lambda drama, config: (_ for _ in ()).throw(ValueError("no api")))
    monkeypatch.setattr(
        collections,
        "fetch_page",
        lambda url, config: f'<a href="/shortdrama/episode/{DRAMA}/1">one</a>'
        f'<a href="/shortdrama/episode/{DRAMA}/2">two</a>',
    )
    result = probe(URL, Config(tmp_path, tmp_path))
    assert result["extractor"] == "TikTok Short Drama"
    assert [entry["index"] for entry in result["collection"]["entries"]] == [1, 2]


def test_cookie_header_reads_only_tiktok_cookies(tmp_path):
    cookie = tmp_path / "cookies.txt"
    cookie.write_text(
        "# Netscape HTTP Cookie File\n"
        ".tiktok.com\tTRUE\t/\tTRUE\t0\tsessionid\tabc\n"
        "#HttpOnly_.tiktok.com\tTRUE\t/\tTRUE\t0\thttp_only\tdef\n"
        ".example.com\tTRUE\t/\tFALSE\t0\tother\tghi\n"
    )
    header = collections.cookie_header(cookie)
    assert "sessionid=abc" in header
    assert "http_only=def" in header
    assert "other" not in header
    entries = collections.cookie_entries(cookie)
    assert {entry[2] for entry in entries} == {"tiktok.com"}
    assert collections.cookie_header(None) == ""
