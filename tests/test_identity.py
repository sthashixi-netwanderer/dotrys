from dotrys.identity import keys_for_job, keys_for_url


def test_youtube_video_and_playlist_identities_match_across_url_shapes():
    watch = keys_for_url("https://www.youtube.com/watch?v=abcdefghijk&list=PL123&t=30")
    short = keys_for_url("https://youtu.be/abcdefghijk")
    playlist = keys_for_url("https://www.youtube.com/playlist?list=PL123")
    assert "youtube:video:abcdefghijk" in watch & short
    assert "youtube:playlist:PL123" in watch & playlist


def test_tiktok_drama_and_collection_identities_match():
    drama = keys_for_url("https://www.tiktok.com/shortdrama/episode/7720847348070519826/17")
    assert "tiktok:drama:7720847348070519826" in drama
    assert "collection:7720847348070519826" in drama
    job = keys_for_job({
        "url": "https://www.tiktok.com/@creator/video/7000000000000000001",
        "collection_id": "7720847348070519826",
    })
    assert "collection:7720847348070519826" in job
    assert "tiktok:video:7000000000000000001" in job


def test_generic_urls_are_normalized_without_fragments_or_default_ports():
    first = keys_for_url("HTTPS://Example.COM:443/file.zip?x=1#section")
    second = keys_for_url("https://example.com/file.zip?x=1")
    assert first & second == {"url:https://example.com/file.zip?x=1"}
