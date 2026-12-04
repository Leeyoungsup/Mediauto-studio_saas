import asyncio
from io import BytesIO
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app.repositories.application_store import document_matches
from app.routers import cell_annotation as ca


def setup_export(tmp_path, monkeypatch, exists=True, termination_statuses=('pending',)):
    project = tmp_path / 'project'
    project.mkdir()
    slide = project / 'slide.ndpi'
    slide.touch()
    info = SimpleNamespace(file_path=str(slide))
    cache = tmp_path / 'cache'
    (cache / 'patches').mkdir(parents=True)
    patches = []
    for index, termination_status in enumerate(termination_statuses, start=1):
        patch_id = f'patch_{index}'
        (cache / 'patches' / f'{patch_id}.jpeg').write_bytes(b'cached-jpeg')
        patch = {'str_slide_id': ca.slide_cache_key(str(slide)),
                 'str_patch_id': patch_id, 'str_status': 'required',
                 'int_x': 100, 'int_y': 200, 'int_w': 50, 'int_h': 50}
        if termination_status is not None:
            patch['str_termination_status'] = termination_status
        patches.append(patch)
    queries = []
    class Collection:
        def find(self, query, projection):
            queries.append(query)
            return self
        def sort(self, order): return self
        async def to_list(self, length):
            return [patch for patch in patches if document_matches(patch, queries[-1])][:length]
    saved = AsyncMock(return_value={'list_cells': [{'id': 'manual'}]})
    db = SimpleNamespace(patch_annotation_status=Collection(),
                         patch_cell_annotations=SimpleNamespace(find_one=saved))
    monkeypatch.setattr(ca, '_require_db', lambda: db)
    monkeypatch.setattr(ca, 'safe_subpath', lambda _: project)
    monkeypatch.setattr(ca, '_slide_info', lambda _: info)
    monkeypatch.setattr(ca, '_cell_annotation_slide_dir', lambda _: cache)
    monkeypatch.setattr(ca, '_read_indexed_assistance', lambda *args:
                        ({'total_labels': 1, 'classes': [{'id': '0', 'name': 'Tumor'}]},
                         [(7, [105, 205, 10, 10, 110, 210, '0', .9])]) if exists else ({}, []))
    monkeypatch.setattr(ca, '_assistance_class_lookup', lambda *args: {'0': {'id': '0', 'name': 'Tumor'}})
    return queries


def test_selected_ai_exports_pending_patches_with_local_labels(tmp_path, monkeypatch):
    queries = setup_export(tmp_path, monkeypatch)
    response = asyncio.run(ca.download_termination_completed_cell_patches(
        'project', {'str_login_id': 'other_admin', 'str_role': 'admin'}, 'selected_ai'))
    try:
        with zipfile.ZipFile(response.path) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            assert manifest['total_patches'] == 1
            assert manifest['label_source'] == 'ai_assistance'
            name = next(n for n in archive.namelist() if n.endswith('/patch_1.json'))
            payload = json.loads(archive.read(name))
            assert payload['reviewed'] is False
            assert payload['termination_status'] == 'pending'
            assert payload['cells'][0]['id'] == 'assist_7'
            assert payload['cells'][0]['local_coordinates'][0] == [5, 5]
            assert payload['cells'][0]['confidence'] == .9
            assert payload['patch']['int_x'] == 100
            assert archive.read(name.replace('.json', '.jpeg')) == b'cached-jpeg'
        assert queries[0]['str_termination_status'] == {'$ne': 'completed'}
    finally:
        Path(response.path).unlink()


def test_missing_ai_fails_without_empty_success_zip(tmp_path, monkeypatch):
    setup_export(tmp_path, monkeypatch, exists=False)
    with pytest.raises(HTTPException) as error:
        asyncio.run(ca.download_termination_completed_cell_patches(
            'project', {'str_login_id': 'other_admin', 'str_role': 'admin'}, 'selected_ai'))
    assert error.value.status_code == 409


def test_patch_export_routes_separate_completed_and_unfinished_patches(tmp_path, monkeypatch):
    setup_export(tmp_path, monkeypatch, termination_statuses=('pending', 'completed', 'current', None))
    app = FastAPI()
    app.include_router(ca.router)
    app.dependency_overrides[ca.get_current_user] = lambda: {
        'str_login_id': 'admin', 'str_role': 'admin',
    }
    with TestClient(app) as client:
        for route, suffix, mode, patch_ids in (
            ('selected-ai-export', 'selected_ai_cell_patches', 'selected_ai', {'patch_1', 'patch_3', 'patch_4'}),
            ('termination-export?mode=selected_ai', 'selected_ai_cell_patches', 'selected_ai', {'patch_1', 'patch_3', 'patch_4'}),
            ('termination-export', 'termination_completed_cell_patches', 'completed', {'patch_2'}),
        ):
            response = client.get(f'/projects/project/{route}')
            assert response.status_code == 200
            assert f'project_{suffix}.zip' in response.headers['content-disposition']
            with zipfile.ZipFile(BytesIO(response.content)) as archive:
                manifest = json.loads(archive.read('manifest.json'))
                assert manifest['export_mode'] == mode
                assert manifest['total_patches'] == len(patch_ids)
                assert set(manifest['slides'][0]['patches']) == patch_ids
                assert {Path(name).stem for name in archive.namelist() if name.endswith('.jpeg')} == patch_ids
                assert {Path(name).stem for name in archive.namelist() if '/' in name and name.endswith('.json')} == patch_ids


def test_selected_ai_export_requires_at_least_one_unfinished_patch(tmp_path, monkeypatch):
    setup_export(tmp_path, monkeypatch, termination_statuses=('completed',))
    with pytest.raises(HTTPException) as error:
        asyncio.run(ca.download_selected_ai_cell_patches(
            'project', {'str_login_id': 'admin', 'str_role': 'admin'}))
    assert error.value.status_code == 404
    assert 'incomplete Termination' in error.value.detail


def test_completed_export_keeps_completed_filter(tmp_path, monkeypatch):
    queries = setup_export(tmp_path, monkeypatch)
    response = asyncio.run(ca.download_termination_completed_cell_patches(
        'project', {'str_login_id': 'admin'}))
    try:
        assert queries[0]['str_termination_status'] == 'completed'
    finally:
        Path(response.path).unlink()


@pytest.mark.parametrize('mode', ['completed', 'selected_ai'])
@pytest.mark.parametrize('user', [
    {'str_login_id': 'youngseoplee', 'str_name': 'YoungSeopLee'},
    {'str_login_id': 'other', 'str_name': 'admin'},
    {'str_name': 'admin'},
])
def test_ai_export_retains_account_restriction(mode, user):
    with pytest.raises(HTTPException) as error:
        asyncio.run(ca.download_termination_completed_cell_patches(
            'project', user, mode))
    assert error.value.status_code == 403


@pytest.mark.parametrize('role', ['doctor', 'labeler', 'viewer', None])
def test_ai_export_rejects_non_admin_even_with_admin_login(role):
    with pytest.raises(HTTPException) as error:
        asyncio.run(ca.download_termination_completed_cell_patches(
            'project', {'str_login_id': 'admin', 'str_role': role}, 'selected_ai'))
    assert error.value.status_code == 403


def test_completed_export_keeps_login_restriction_for_other_admins():
    with pytest.raises(HTTPException) as error:
        asyncio.run(ca.download_termination_completed_cell_patches(
            'project', {'str_login_id': 'other_admin', 'str_role': 'admin'}, 'completed'))
    assert error.value.status_code == 403
