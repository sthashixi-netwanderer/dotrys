import json
import subprocess

import pytest

from dotrys import discover
from dotrys.config import Config
from dotrys.store import Store


def test_tiktok_keyword_search_uses_the_catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(
        discover,
        "browser_catalog",
        lambda config: [
            {"id": "1", "title": "Love drama", "episode_count": 3, "free": True, "url": "u1"},
            {"id": "2", "title": "Love but paid", "episode_count": 3, "free": False, "url": "u2"},
            {"id": "3", "title": "Other drama", "episode_count": 3, "free": True, "url": "u3"},
        ],
    )
    result = discover.tiktok_dramas("love", Config(tmp_path, tmp_path))
    assert [drama["id"] for drama in result["dramas"]] == ["1"]


def test_tiktok_catalog_skips_archived_dramas(tmp_path, monkeypatch):
    monkeypatch.setattr(
        discover,
        "browser_catalog",
        lambda config: [
            {"id": "7000000000000000001", "title": "Kept", "episode_count": 3, "free": True, "url": "https://www.tiktok.com/shortdrama/7000000000000000001"},
            {"id": "7000000000000000002", "title": "Archived", "episode_count": 3, "free": True, "url": "https://www.tiktok.com/shortdrama/7000000000000000002"},
        ],
    )
    result = discover.tiktok_dramas(
        "", Config(tmp_path, tmp_path), archived={"collection:7000000000000000002"}
    )
    assert [drama["id"] for drama in result["dramas"]] == ["7000000000000000001"]


def test_youtube_search_skips_archived_videos(tmp_path):
    entries = [
        {"title": "Kept", "url": "https://www.youtube.com/watch?v=kept0000001"},
        {"title": "Archived", "url": "https://www.youtube.com/watch?v=archived001"},
    ]

    def runner(payload, stop, progress, timeout=None):
        return {"entries": entries, "note": None}

    result = discover.youtube_search(
        "test", Config(tmp_path, tmp_path), runner=runner, archived={"youtube:video:archived001"}
    )
    assert [video["title"] for video in result["videos"]] == ["Kept"]


def test_tiktok_keyword_search_explains_unavailable_catalog(tmp_path, monkeypatch):
    def unavailable(_config):
        raise ValueError("Add TikTok cookies in Settings to browse the catalog.")

    monkeypatch.setattr(discover, "browser_catalog", unavailable)
    result = discover.tiktok_dramas("love", Config(tmp_path, tmp_path))
    assert result["dramas"] == []
    assert "cookies" in result["note"]


def test_collect_drama_cards_from_nested_payloads():
    found = {}
    discover.collect_drama_cards(
        {
            "itemList": [
                {"dramaInfo": {"dramaID": "123", "dramaName": "One", "numVideos": 5, "isLimitedFree": True}}
            ],
            "dramaList": [{"dramaID": "456", "dramaName": "Two", "cover": "x"}],
        },
        found,
    )
    assert set(found) == {"123", "456"}
    assert found["123"]["episode_count"] == 5
    assert found["123"]["free"] is True
    assert found["456"]["free"] is None


def test_catalog_worker_output_is_parsed(tmp_path, monkeypatch):
    cookie = tmp_path / "cookies.txt"
    cookie.write_text("# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t0\ts\tv\n")
    config = Config(tmp_path, tmp_path, cookie_file=cookie)
    monkeypatch.setattr(
        discover.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 0, json.dumps([{"id": "1", "title": "One"}, {"bad": True}]), ""
        ),
    )
    assert discover._catalog_in_browser(config) == [{"id": "1", "title": "One"}]
    monkeypatch.setattr(
        discover.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 1, "", "browser missing"),
    )
    with pytest.raises(ValueError, match="browser missing"):
        discover._catalog_in_browser(config)


def test_catalog_is_cached(tmp_path, monkeypatch):
    calls = []

    def fetch(_config):
        calls.append(1)
        return [{"id": "1", "title": "Cached", "episode_count": 1, "free": True, "url": "u"}]

    monkeypatch.setattr(discover, "_catalog_in_browser", fetch)
    discover.CATALOG.update(at=0, key=None, items=[])
    config = Config(tmp_path, tmp_path)
    assert discover.browser_catalog(config) == discover.browser_catalog(config)
    assert len(calls) == 1
    discover.CATALOG.update(at=0, key=None, items=[])


def test_tiktok_hides_non_free_dramas(tmp_path, monkeypatch):
    monkeypatch.setattr(
        discover, "fetch_episode_list",
        lambda drama, config: {"title": "Paid drama", "episode_count": 8, "numbers": list(range(1, 9)), "free": False},
    )
    result = discover.tiktok_dramas("7720847348070519826", Config(tmp_path, tmp_path))
    assert result["dramas"] == []
    assert "not free" in result["note"]


def test_tiktok_includes_free_dramas(tmp_path, monkeypatch):
    monkeypatch.setattr(
        discover, "fetch_episode_list",
        lambda drama, config: {"title": "Free drama", "episode_count": 8, "numbers": list(range(1, 9)), "free": True},
    )
    result = discover.tiktok_dramas("https://www.tiktok.com/shortdrama/episode/7720847348070519826/3",
                                    Config(tmp_path, tmp_path))
    assert result["dramas"][0]["title"] == "Free drama"
    assert result["dramas"][0]["episode_count"] == 8
    assert result["dramas"][0]["free"] is True
    assert result["note"] is None


def test_youtube_search_builds_a_bounded_flat_search(tmp_path):
    calls = []

    def runner(payload, stop, progress, timeout=None):
        calls.append((payload, timeout))
        return {"entries": [{"title": "A video", "url": "https://www.youtube.com/watch?v=abc"}], "note": None}

    config = Config(tmp_path, tmp_path)
    result = discover.youtube_search("lofi", config, runner=runner)
    payload, timeout = calls[0]
    assert payload["command"] == "search"
    assert payload["query"] == "lofi"
    assert payload["limit"] == 12
    assert timeout == 45
    assert result["videos"][0]["title"] == "A video"
    assert result["videos"][0]["thumbnail"] is None


def test_discovery_queries_are_validated(tmp_path):
    with pytest.raises(ValueError, match="Enter a search"):
        discover.youtube_search("   ", Config(tmp_path, tmp_path))
    with pytest.raises(ValueError, match="200"):
        discover.youtube_search("a" * 201, Config(tmp_path, tmp_path))
    assert discover.clean_query("\x01") == ""
    with pytest.raises(ValueError, match="Enter a search"):
        discover.youtube_search("\x01", Config(tmp_path, tmp_path))


def test_youtube_search_paginates_through_chunks(tmp_path):
    entries = [
        {"title": f"Video {number}", "url": f"https://www.youtube.com/watch?v={number:011d}"}
        for number in range(30)
    ]
    seen = []

    def runner(payload, stop, progress, timeout=None):
        seen.append(payload["limit"])
        return {"entries": entries[: payload["limit"]], "note": None}

    config = Config(tmp_path, tmp_path)
    page = discover.youtube_search("lofi", config, offset=10, limit=5, runner=runner)
    assert seen == [15]
    assert [video["title"] for video in page["videos"]] == [f"Video {number}" for number in range(10, 15)]
    assert page["offset"] == 10
    assert page["has_more"] is True


def test_thumbnail_tokens_are_opaque_and_bounded():
    discover.THUMBNAIL_URLS.clear()
    local = discover.register_thumbnail("https://example.com/cover.jpg")
    assert local and local.startswith("/api/discover/thumbnail/")
    token = local.rsplit("/", 1)[-1]
    assert discover.resolve_thumbnail(token) == "https://example.com/cover.jpg"
    assert discover.resolve_thumbnail("0" * 24) is None
    assert discover.register_thumbnail("javascript:alert(1)") is None


def test_collection_folder_history_recovers_playlist_suffix(tmp_path):
    from dotrys.history import keys_for_download_folder

    folder = tmp_path / "Album - SWAGUU [MzqlCmPk]"
    folder.mkdir()
    assert "collection-suffix:MzqlCmPk" in keys_for_download_folder(folder)


def test_downloaded_folder_history_hides_tiktok_drama_and_youtube_video(tmp_path, monkeypatch):
    from dotrys.history import reconcile_download_history

    downloads = tmp_path / "downloads"
    drama_id = "7707104580752151559"
    drama_folder = downloads / f"Dragon King on Dung Duty! [{drama_id[-8:]}]"
    drama_folder.mkdir(parents=True)
    (drama_folder / ".archive.txt").write_text("tiktok 7707104666911378706\n")
    youtube_folder = downloads / "Old YouTube download [abc12345]"
    youtube_folder.mkdir()
    (youtube_folder / ".archive.txt").write_text("youtube archived001\n")
    store = Store(tmp_path / "queue.db")
    reconcile_download_history(store, downloads)
    archived = store.archive_keys()
    store.close()

    monkeypatch.setattr(
        discover,
        "browser_catalog",
        lambda config: [
            {
                "id": drama_id,
                "title": "Dragon King on Dung Duty!",
                "episode_count": 60,
                "free": True,
                "url": f"https://www.tiktok.com/shortdrama/{drama_id}",
            },
            {
                "id": "7707104580752151500",
                "title": "Fresh drama",
                "episode_count": 10,
                "free": True,
                "url": "https://www.tiktok.com/shortdrama/7707104580752151500",
            },
        ],
    )
    dramas = discover.tiktok_dramas("", Config(tmp_path, tmp_path), archived=archived)
    assert [drama["title"] for drama in dramas["dramas"]] == ["Fresh drama"]

    def runner(payload, stop, progress, timeout=None):
        return {
            "entries": [
                {"title": "Kept", "url": "https://www.youtube.com/watch?v=kept0000001"},
                {"title": "Downloaded", "url": "https://www.youtube.com/watch?v=archived001"},
            ],
            "note": None,
        }

    videos = discover.youtube_search("test", Config(tmp_path, tmp_path), runner=runner, archived=archived)
    assert [video["title"] for video in videos["videos"]] == ["Kept"]


def test_youtube_search_expands_past_archived_results(tmp_path):
    entries = [
        {
            "title": f"Downloaded {number}",
            "url": f"https://www.youtube.com/watch?v=archived{number:03d}",
        }
        for number in range(12)
    ] + [
        {
            "title": f"Fresh {number}",
            "url": f"https://www.youtube.com/watch?v=freshvid{number:03d}",
        }
        for number in range(12)
    ]
    seen = []

    def runner(payload, stop, progress, timeout=None):
        seen.append(payload["limit"])
        return {"entries": entries[: payload["limit"]], "note": None}

    archived = {f"youtube:video:archived{number:03d}" for number in range(12)}
    result = discover.youtube_search(
        "test", Config(tmp_path, tmp_path), runner=runner, archived=archived
    )
    assert [video["title"] for video in result["videos"]] == [f"Fresh {number}" for number in range(12)]
    assert seen == [12, 24]
