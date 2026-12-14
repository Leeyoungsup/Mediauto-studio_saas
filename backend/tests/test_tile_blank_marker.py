import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image
from fastapi import HTTPException

from app.tile_generator import (
    _mark_blank_tile,
    _save_jpeg,
    _tile_result_exists,
    blank_tile_marker_exists,
    read_region_for_output,
)
from app.philips_proxy import PhilipsSlideProxy
from app.routers import tiles as tile_routes


class TileBlankMarkerTests(unittest.TestCase):
    def test_blank_marker_is_replaced_by_rendered_tile(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path_tile = Path(temp_dir) / "1" / "2_3.jpeg"
            _mark_blank_tile(path_tile)

            self.assertFalse(path_tile.exists())
            self.assertTrue(blank_tile_marker_exists(path_tile))
            self.assertTrue(_tile_result_exists(path_tile))

            image = Image.new("RGB", (32, 32), (120, 30, 80))
            try:
                _save_jpeg(image, path_tile, 85)
            finally:
                image.close()

            self.assertTrue(path_tile.exists())
            self.assertFalse(blank_tile_marker_exists(path_tile))
            self.assertTrue(_tile_result_exists(path_tile))

    def test_partial_cache_tile_is_served_before_complete_marker(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path_root = Path(temp_dir)
            path_tile = path_root / "1" / "2_2.jpeg"
            path_tile.parent.mkdir(parents=True)
            image = Image.new("RGB", (32, 32), (120, 30, 80))
            try:
                image.save(path_tile, "JPEG")
            finally:
                image.close()

            info = SimpleNamespace(file_path="/fake/slide.zip")
            with (
                patch.object(tile_routes, "_find_and_open", return_value=info),
                patch.object(tile_routes, "get_tiles_dir_for_path", return_value=path_root),
                patch.object(tile_routes, "tile_cache_matches_file", return_value=True),
                patch.object(tile_routes, "notify_viewer_activity"),
            ):
                response = asyncio.run(
                    tile_routes.get_tile(None, "slide-id", 1, 2, 2, {})
                )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(Path(response.path), path_tile)

    def test_blank_marker_returns_cacheable_white_tile(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path_root = Path(temp_dir)
            path_tile = path_root / "1" / "2_2.jpeg"
            _mark_blank_tile(path_tile)

            info = SimpleNamespace(file_path="/fake/slide.zip")
            with (
                patch.object(tile_routes, "_find_and_open", return_value=info),
                patch.object(tile_routes, "get_tiles_dir_for_path", return_value=path_root),
                patch.object(tile_routes, "tile_cache_matches_file", return_value=True),
                patch.object(tile_routes, "notify_viewer_activity"),
            ):
                response = asyncio.run(
                    tile_routes.get_tile(None, "slide-id", 1, 2, 2, {})
                )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "public, max-age=604800")

    def test_cached_raw_tile_can_convert_under_inline_load(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path_root = Path(temp_dir)
            raw_path = path_root / "0" / "2_3.jpeg"
            raw_path.parent.mkdir()
            with Image.new("RGB", (32, 32), (120, 30, 80)) as image:
                image.save(raw_path, "JPEG")
            info = SimpleNamespace(file_path="/fake/slide.ndpi")

            async def get_tiles():
                return await asyncio.gather(*(
                    tile_routes.get_tile_ndp(None, "slide-id", 0, 2, 3, {})
                    for _ in range(3)
                ))

            with (
                patch.object(tile_routes, "_find_and_open", return_value=info),
                patch.object(tile_routes, "get_tiles_dir_for_path", return_value=path_root),
                patch.object(tile_routes, "notify_viewer_activity"),
                patch.object(tile_routes, "_INLINE_ACTIVE", 100),
                patch.object(tile_routes, "_convert_cached_ndp_tile",
                             wraps=tile_routes._convert_cached_ndp_tile) as convert,
            ):
                responses = asyncio.run(get_tiles())

            path_ndp = path_root / "ndpmatch" / "0" / raw_path.name
            self.assertTrue(path_ndp.is_file())
            self.assertNotEqual(path_ndp.read_bytes(), raw_path.read_bytes())
            for response in responses:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(Path(response.path), path_ndp)
            convert.assert_called_once_with(raw_path, path_ndp)

    def test_philips_new_blank_tile_is_served_on_first_request(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path_tile = Path(temp_dir) / "2" / "1_1.jpeg"
            info = SimpleNamespace(file_path="/fake/slide.i2syntax", slide=SimpleNamespace())

            async def generate_blank(*args, **kwargs):
                _mark_blank_tile(path_tile)
                return False

            with (
                patch.object(tile_routes, "_ensure_philips_tile", new=AsyncMock(side_effect=generate_blank)),
                patch.object(tile_routes, "request_priority_tile"),
                patch.object(tile_routes, "_can_inline_generate", return_value=True),
            ):
                response = asyncio.run(
                    tile_routes._missing_philips_tile_response(None, info, "slide.i2syntax", 2, 1, 1, path_tile)
                )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "public, max-age=604800")

    def test_philips_reads_an_exact_aligned_native_level(self):
        slide = PhilipsSlideProxy.__new__(PhilipsSlideProxy)
        slide.level_downsamples = [1, 2, 4, 8]
        slide.read_region = Mock()
        read_region_for_output(slide, (8192, 16384), (8192, 8192), (1024, 1024))
        slide.read_region.assert_called_once_with((8192, 16384), 3, (1024, 1024))

    def test_philips_keeps_level_zero_when_native_read_would_change_bounds(self):
        slide = PhilipsSlideProxy.__new__(PhilipsSlideProxy)
        slide.level_downsamples = [1, 2, 4]
        for location, scene_size in (
            ((8193, 16384), (4096, 4096)),
            ((8192, 16384), (8192, 8192)),
            ((8192, 16384), (4096, 2048)),
            ((8192, 16384), (1024, 1024)),
        ):
            with self.subTest(location=location, scene_size=scene_size):
                slide.read_region = Mock()
                read_region_for_output(slide, location, scene_size, (1024, 1024))
                slide.read_region.assert_called_once_with(location, 0, scene_size)

    def test_disconnected_request_sets_worker_cancel_event(self):
        bool_worker_started = threading.Event()
        bool_worker_cancelled = threading.Event()

        class DisconnectedRequest:
            async def is_disconnected(self):
                return True

        def cancellable_job(cancel_event):
            bool_worker_started.set()
            if cancel_event.wait(2):
                bool_worker_cancelled.set()
            return None

        async def run_job():
            with self.assertRaises(HTTPException) as context:
                await tile_routes._run_viewer_job(DisconnectedRequest(), cancellable_job)
            self.assertEqual(context.exception.status_code, 499)

        asyncio.run(run_job())
        self.assertTrue(bool_worker_started.wait(1))
        self.assertTrue(bool_worker_cancelled.wait(1))

    def test_response_timeout_does_not_cancel_running_tile_generation(self):
        bool_worker_started = threading.Event()
        bool_release_worker = threading.Event()
        bool_worker_finished = threading.Event()
        bool_cancel_seen = threading.Event()

        class ConnectedRequest:
            async def is_disconnected(self):
                return False

        def slow_tile_job(cancel_event):
            bool_worker_started.set()
            bool_release_worker.wait(2)
            if cancel_event.is_set():
                bool_cancel_seen.set()
            bool_worker_finished.set()
            return None

        async def run_job():
            with self.assertRaises(HTTPException) as context:
                await tile_routes._run_viewer_job(
                    ConnectedRequest(),
                    slow_tile_job,
                    timeout_seconds=0.01,
                )
            self.assertEqual(context.exception.status_code, 503)

        asyncio.run(run_job())
        self.assertTrue(bool_worker_started.wait(1))
        bool_release_worker.set()
        self.assertTrue(bool_worker_finished.wait(1))
        self.assertFalse(bool_cancel_seen.is_set())


if __name__ == "__main__":
    unittest.main()
