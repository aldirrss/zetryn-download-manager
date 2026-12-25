from zdm import thumbnails
from zdm.models import Job


def test_thumbnail_is_cached_and_removed(server, media, tmp_path):
    (media / "t.jpg").write_bytes(b"image")
    job = Job(source_url="u", thumbnail_url=f"{server.url}/t.jpg")
    path = thumbnails.fetch(job, tmp_path)
    assert path.read_bytes() == b"image"
    server.requests.clear()
    assert thumbnails.fetch(job, tmp_path) == path and server.requests == []
    thumbnails.forget(job, tmp_path)
    assert not path.exists()


def test_bad_thumbnails_are_skipped(server, media, tmp_path, monkeypatch):
    monkeypatch.setattr(thumbnails, "MAX_BYTES", 10)
    (media / "big.jpg").write_bytes(b"x" * 11)
    for url in ("", "file:///etc/passwd", f"{server.url}/missing.jpg", f"{server.url}/big.jpg"):
        assert thumbnails.fetch(Job(source_url="u", thumbnail_url=url), tmp_path) is None
    assert list(tmp_path.iterdir()) == []
