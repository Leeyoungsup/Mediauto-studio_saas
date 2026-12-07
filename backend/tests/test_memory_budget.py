from types import SimpleNamespace

import pytest
from PIL import Image, ImageChops

from app import memory_budget, tile_generator, tile_worker
from app.memory_budget import GIB, MemoryBudget


def test_native_windows_reads_physical_memory(monkeypatch):
    def get_memory(status_pointer):
        status = status_pointer._obj
        assert status.length == 64
        status.total = 32 * GIB
        status.available = 3 * GIB
        return True

    monkeypatch.setattr(
        memory_budget.ctypes, "windll",
        SimpleNamespace(kernel32=SimpleNamespace(GlobalMemoryStatusEx=get_memory)),
        raising=False,
    )
    assert memory_budget._windows_memory() == MemoryBudget(32 * GIB, 3 * GIB)


@pytest.mark.parametrize("legacy", [False, True])
def test_effective_memory_obeys_parent_cgroup_limit(tmp_path, monkeypatch, legacy):
    root = tmp_path / "cgroup"
    parent = root / "memory" / "parent" if legacy else root / "parent"
    child = parent / "app"
    child.mkdir(parents=True)
    limit = "memory.limit_in_bytes" if legacy else "memory.max"
    usage = "memory.usage_in_bytes" if legacy else "memory.current"
    (parent / limit).write_text(str(24 * GIB))
    (parent / usage).write_text(str(23 * GIB))
    (parent / "memory.stat").write_text(
        f"{'total_inactive_file' if legacy else 'inactive_file'} {3 * GIB}\n"
    )
    (child / limit).write_text(str(1 << 62) if legacy else "max")
    membership = "3:memory:/parent/app" if legacy else "0::/parent/app"
    monkeypatch.setattr(memory_budget, "_linux_host_memory", lambda: MemoryBudget(128 * GIB, 80 * GIB))
    original_read = memory_budget.Path.read_text

    def read_text(path, *args, **kwargs):
        if str(path) == "/proc/self/cgroup":
            return membership
        if path.is_relative_to("/sys/fs/cgroup"):
            path = root / path.relative_to("/sys/fs/cgroup")
        return original_read(path, *args, **kwargs)

    monkeypatch.setattr(memory_budget.Path, "read_text", read_text)
    budget = memory_budget._read_memory()
    assert budget == MemoryBudget(24 * GIB, 4 * GIB)
    assert budget.compact and budget.pressured and not budget.critical


@pytest.mark.parametrize(
    ("total", "available", "workers"),
    [(32, 22, 1), (32, 1, 0), (64, 5, 1), (64, 44, 3)],
)
def test_whole_slide_worker_parallelism(monkeypatch, total, available, workers):
    monkeypatch.setattr(tile_worker, "get_memory_budget", lambda: MemoryBudget(total * GIB, available * GIB))
    monkeypatch.setattr(tile_worker, "viewer_recent", lambda _: False)
    monkeypatch.setattr(tile_worker, "INT_TILE", 4)
    monkeypatch.setattr(tile_worker, "IDLE_PARALLELISM", 3)
    assert tile_worker._adaptive_parallelism(6) == workers


def test_compact_tile_matches_full_read_without_resize_seams(monkeypatch):
    class Slide:
        def __init__(self, source):
            self.source = source
            self.reads = []

        def read_region(self, location, level, size):
            self.reads.append(size)
            x, y = location
            return self.source.crop((x, y, x + size[0], y + size[1]))

    span, out_size = 4096, 1024
    with Image.effect_noise((span, span), 70) as noise, noise.convert("RGBA") as source:
        source.putalpha(noise)
        slide = Slide(source)
        monkeypatch.setattr(tile_generator, "get_memory_budget", lambda: MemoryBudget(32 * GIB, 16 * GIB))
        compact = tile_generator.render_tile_rgb(slide, (0, 0), span, out_size, None)
        assert len(slide.reads) > 1
        assert all(height <= 1024 + 6 * (span // out_size) for _, height in slide.reads)
        full = tile_generator.render_tile_rgb(slide, (0, 0), span, out_size, None, bounded=False)
        try:
            with ImageChops.difference(compact, full) as difference:
                assert difference.getbbox() is None
        finally:
            compact.close()
            full.close()


def test_compact_thumbnail_does_not_read_the_entire_level(monkeypatch):
    class Slide:
        dimensions = (5000, 3600)
        level_dimensions = [dimensions]
        level_downsamples = [1]

        def get_best_level_for_downsample(self, downsample):
            return 0

        def read_region(self, location, level, size):
            assert max(size) < 2200
            return Image.new("RGB", size, "navy")

    monkeypatch.setattr(tile_generator, "get_memory_budget", lambda: MemoryBudget(32 * GIB, 16 * GIB))
    with tile_generator.render_pyramid_thumbnail(Slide(), 500) as thumbnail:
        assert thumbnail.size == (500, 360)
        assert thumbnail.getextrema() == ((0, 0), (0, 0), (128, 128))
