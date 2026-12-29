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
        [['Quanti Stomach PDL1', paths[3], paths[1]], ['Quanti Breast PDL1', paths[2], paths[0]]]);
    assert.equal(buildCatalog([{ path: paths[0] }])[0].datasets.length, 1);
});

test('new collections use their own editable description and no unrelated illustration', () => {
    const [card] = buildCatalog([{ name: 'example', info: { title: 'New AI', description: 'Review' } }]);
    assert.equal(card.title, 'New AI');
    assert.equal(card.summary, 'Review');
    assert.equal(card.image, undefined);
    assert.deepEqual(buildCatalog([]), []);
});

test('marker collections are shared with Virtual Stain only when configured', () => {
    const info = { project_ai_enabled: true, project_ai_tasks: [{ model: 'VS IHC' }] };
    const projects = [{ path: 'IHC(HER2)', info }, { path: 'IHC(ER,PR)' }, { path: 'IHC(KI-67)' }];
    const [ihc, vs] = buildCatalog(projects);
    assert.equal(ihc.title, 'Quanti Breast IHC');
    assert.equal(ihc.datasets.length, 3);
    assert.equal(vs.title, 'VS General IHC');
    assert.deepEqual(vs.datasets.map(item => item.path), ['IHC(HER2)']);
    info.project_ai_enabled = false;
    assert.equal(buildCatalog(projects).length, 1);
});

test('Precise shares only H&E collections and keeps its own viewer and snapshots', async () => {
    const { categories, reviewCatalog, collectionUrl } = await import('../js/product-data.js');
    assert.deepEqual(categories, ['Quanti', 'Research', 'Precise', 'Dx']);
    const projects = ['HnE(BR)', 'HnE(ST)', 'IHC(HER2)', 'Dicom'].map(path => ({path}));
    projects[2].info = {project_ai_enabled:true, project_ai_tasks:[{model:'VS IHC'}]};
    const catalog = reviewCatalog(projects);
    assert.deepEqual(reviewCatalog([{path:'leica_pd-l1_st_mqkbqqym'}]), []);
    assert.ok(!catalog.some(card => card.annotation));
    const precise = catalog.filter(c => c.category === 'Precise');
    assert.deepEqual(precise.map(c => c.title), ['Precise Stomach HE', 'Precise Breast HE']);
    for (const [index, path] of ['HnE(ST)', 'HnE(BR)'].entries()) {
        const card = precise[index];
        assert.deepEqual(card.datasets.map(d => d.path), [path]);
        assert.equal(collectionUrl(card, path), '/ai?path=' + path + '&product=precise');
        assert.equal(collectionUrl({}, path), '/ai?path=' + path);
    }
    assert.equal(catalog.find(c => c.family === 'Virtual Stain').category, 'Research');
    assert.equal(reviewCatalog([{path:'HnE(ST)'}]).filter(c => c.precise).length, 1);
});
