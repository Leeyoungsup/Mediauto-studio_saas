import base64

from scripts import build_review_snapshots as builder


def test_overview_and_detail_use_same_center_and_viewer_pyramid(tmp_path, monkeypatch):
    calls = []

    def record(folder, x, y, field, width, height, ndp):
        calls.append((folder.name, x, y, field, width, height, ndp))
        return []

    monkeypatch.setattr(builder, "tiles", record)
    builder.slide_views(tmp_path, 8500, 9000, True)
    assert calls == [
        ("1", 8500, 9000, (10240, 6400), 4096, 4096, True),
        ("0", 8500, 9000, (1280, 800), 1024, 1024, True),
    ]


def test_viewer_colors_are_applied_once_per_tile(tmp_path, monkeypatch):
    raw = tmp_path / "1"
    raw.mkdir()
    (raw / "0_0.jpeg").write_bytes(b"base")
    calls = []

    def convert(source, target):
        calls.append(source)
        target.parent.mkdir(parents=True)
        target.write_bytes(b"corrected")

    monkeypatch.setattr(builder, "_convert_cached_ndp_tile", convert)
    for ndp, expected in [(True, b"corrected"), (True, b"corrected"), (False, b"base")]:
        tiles = builder.tiles(raw, 2048, 2048, (4096, 2560), 4096, 4096, ndp=ndp)
        assert len(tiles) == 1
        assert base64.b64decode(tiles[0][-1]) == expected
    assert calls == [raw / "0_0.jpeg"]
