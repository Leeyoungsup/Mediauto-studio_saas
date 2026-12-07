import asyncio
import json
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.routers import cell_annotation as ca
from app.cpu_layout import viewer_executor


def test_assistance_filter_and_encoding_leave_event_loop_and_viewer_free(monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    main_thread = threading.get_ident()
    monkeypatch.setattr(ca, '_slide_info', lambda _: SimpleNamespace(file_path='slide.ndpi'))
    monkeypatch.setattr(ca, '_require_db', lambda: SimpleNamespace(patch_annotation_status=SimpleNamespace(
        find_one=AsyncMock(return_value={'str_status':'required'}))))
    monkeypatch.setattr(ca, '_read_indexed_assistance', lambda *args: ({'total_labels':2, 'classes':[{'id':'tumor'}]}, [(1,1),(2,2)]))
    monkeypatch.setattr(ca, '_assistance_class_lookup', lambda *args: {})
    def convert(label, patch, idx, classes):
        assert threading.get_ident() != main_thread
        entered.set()
        assert release.wait(3)
        return {'id':str(idx)} if label == 1 else None
    monkeypatch.setattr(ca, '_assistance_label_to_cell', convert)
    original = ca.JSONResponse
    def response(*args, **kwargs):
        assert threading.get_ident() != main_thread
        return original(*args, **kwargs)
    monkeypatch.setattr(ca, 'JSONResponse', response)
    async def run():
        job = asyncio.create_task(ca.get_patch_labeling_assistance_cells(
            SimpleNamespace(is_disconnected=AsyncMock(return_value=False)), 'slide', 'patch'))
        try:
            for _ in range(100):
                if entered.is_set(): break
                await asyncio.sleep(.01)
            assert entered.is_set()
            assert await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(viewer_executor, lambda: 'tile'), 1) == 'tile'
        finally:
            release.set()
        result = await job
        data = json.loads(result.body)
        assert data['total_labels'] == 2
        assert data['cells'] == [{'id':'1'}]
        assert data['cell_count'] == 1
    asyncio.run(run())


@pytest.mark.parametrize("include_labels", [False, True])
def test_assistance_encoding_in_worker_uses_current_slide_identity(monkeypatch, include_labels):
    main_thread = threading.get_ident()
    info = SimpleNamespace(file_path='project/slide.ndpi')
    slide_id = ca.slide_cache_key(info.file_path)
    monkeypatch.setattr(ca, '_slide_info', lambda _: info)
    def read(_):
        assert threading.get_ident() != main_thread
        payload = {'total_labels': 2, 'classes': [], 'slide_id': 'old', 'slide_cache_key': 'old'}
        if include_labels:
            payload['labels'] = [[], []]
        return payload
    monkeypatch.setattr(ca, '_read_assistance_file' if include_labels else '_read_assistance_status', read)
    request = SimpleNamespace(is_disconnected=AsyncMock(return_value=False))
    result = asyncio.run(ca.get_wsi_labeling_assistance(request, slide_id, include_labels))
    payload = json.loads(result.body)
    assert payload['slide_id'] == payload['slide_cache_key'] == slide_id
    assert payload['exists'] and payload['total_labels'] == 2
    assert ('labels' in payload) == include_labels
