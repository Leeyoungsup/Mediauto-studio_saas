import test from 'node:test';
import assert from 'node:assert/strict';
import { buildCatalog, isAiProject, isAnnotationPath } from '../js/product-data.js';

test('annotation-only roots are excluded even after a display title change', () => {
    const projects = ['dicom_mt8afpnc', 'philips_mrilyv4y', 'unstain_skin_mt865kil']
        .map(path => ({ path, info: { title: 'Renamed' } }));
    for (const project of projects) {
        assert.equal(isAnnotationPath('/' + project.path + '/batch'), true);
        assert.equal(isAiProject(project), false);
    }
    assert.deepEqual(buildCatalog(projects), []);
    assert.equal(projects.length, 3);
    assert.equal(isAnnotationPath('HnE(BR)/Philips'), false);
});

test('PD-L1 collections stay individually addressable under the correct organ', () => {
    const paths = ['KP PD-L1(Breast)', 'leica_pd-l1_st_mqkbqqym', 'pd-l1_br_mssfc5z7', 'IHC(PD-L1)'];
    const cards = buildCatalog(paths.map(path => ({ path })));
    assert.deepEqual(cards.map(c => [c.title, ...c.datasets.map(d => d.path)]),
        [['Breast', paths[2], paths[0]], ['Stomach', paths[3], paths[1]]]);
    assert.equal(buildCatalog([{ path: paths[0] }])[0].datasets.length, 1);
});

test('new collections use their own editable description and no unrelated illustration', () => {
    const [card] = buildCatalog([{ name: 'example', info: { title: 'New AI', description: 'Review' } }]);
    assert.equal(card.title, 'New AI');
    assert.equal(card.summary, 'Review');
    assert.equal(card.image, undefined);
    assert.deepEqual(buildCatalog([]), []);
});
