import importlib.util
import sys
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image

from app import philips_proxy


def test_shared_memory_region_never_encodes_an_extra_file(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "philips_cli", SimpleNamespace(
        _json_default=Mock(), _load_openphi=Mock(), _prime_sdk_dll_paths=Mock(),
    ))
    spec = importlib.util.spec_from_file_location("test_philips_server", philips_proxy.PHILIPS_SERVER)
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)

    image = Image.new("RGBA", (4, 4), "navy")
    save = Mock(side_effect=AssertionError("unexpected PNG encoding"))
    monkeypatch.setattr(image, "save", save)
    monkeypatch.setattr(server, "_get_slide", lambda *args: SimpleNamespace(read_region=lambda *args: image))
    mapping = Mock()
    monkeypatch.setattr(server.mmap, "mmap", Mock(return_value=mapping))
    output = tmp_path / "fallback.png"
    response = server._region({
        "slide": "example.i2syntax", "x": 0, "y": 0, "level": 0, "width": 4, "height": 4,
        "shm_name": "test", "shm_size": 64, "raw_file": True, "output": str(output),
    })

    assert response["ok"] and response["encoding"] == "raw_rgba_shm"
    mapping.write.assert_called_once_with(bytes((0, 0, 128, 255)) * 16)
    save.assert_not_called()
    assert not output.exists()


def test_proxy_uses_one_region_transport_and_preserves_cli_fallback(monkeypatch):
    slide = philips_proxy.PhilipsSlideProxy.__new__(philips_proxy.PhilipsSlideProxy)
    slide._closed = False
    slide.file_path = "example.i2syntax"
    monkeypatch.setattr(philips_proxy, "PHILIPS_RAW_FILE", True)
    monkeypatch.setattr(philips_proxy, "_can_use_shared_memory", lambda *args: True)
    mapping = Mock()
    monkeypatch.setattr(philips_proxy.mmap, "mmap", Mock(return_value=mapping))
    bridge = Mock(return_value={})
    monkeypatch.setattr(philips_proxy, "_run_bridge", bridge)
    monkeypatch.setattr(philips_proxy, "_image_from_bridge_response", Mock())

    slide.read_region((1, 2), 0, (4, 4))

    payload, cli_args = bridge.call_args.args
    assert payload["shm_size"] == 64 and payload["shm_name"]
    assert "raw_file" not in payload and "output" not in payload
    assert not payload["return_image"]
    assert cli_args[0:2] == ["region", slide.file_path] and cli_args[2].endswith(".png")
    mapping.close.assert_called_once()
