import test from 'node:test';
import assert from 'node:assert/strict';
import { initialWorkspace, uploadGroups } from '../js/upload-targets.js';

test('upload links preserve annotation context including legacy paths', () => {
    for (const [query, expected] of [
        ['', 'ai'], ['workspace=ai&path=HnE(ST)', 'ai'],
        ['workspace=annotation&path=HnE(ST)/batch', 'annotation'],
        ['path=KP%20PD-L1(Breast)/batch', 'annotation'],
        ['path=unstain_skin_mt865kil/batch', 'annotation'],
    ]) assert.equal(initialWorkspace(new URLSearchParams(query)), expected);
});

test('upload groups keep annotation-only projects out of AI and avoid duplicate virtual stain targets', () => {
    const info = { project_ai_enabled: true, project_ai_tasks: [{ model: 'VS IHC' }] };
    const projects = [
        { path: 'IHC(HER2)', info }, { path: 'dicom_mt8afpnc' }, { path: 'IHC(ER,PR)', info },
        { path: 'philips_mrilyv4y' }, { path: 'unstain_skin_mt865kil' }, { path: 'new-model' }, { path: 'KP PD-L1(Breast)' },
    ];
    const ai = uploadGroups(projects, 'ai');
    assert.equal(ai[0].title, 'Quanti Breast IHC');
    assert.deepEqual(ai.flatMap(g => g.projects), [projects[0], projects[2], projects[5]]);
    const [dedicated, shared] = uploadGroups(projects, 'annotation');
    assert.deepEqual(dedicated.projects, [projects[1], projects[3], projects[4], projects[6]]);
    assert.deepEqual(shared.projects, ai.flatMap(g => g.projects));
    assert.deepEqual(uploadGroups([], 'ai'), []);
    assert.deepEqual(uploadGroups([], 'annotation'), []);
});
