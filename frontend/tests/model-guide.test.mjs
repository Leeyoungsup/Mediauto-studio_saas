import test from 'node:test';
import assert from 'node:assert/strict';
import { reviewCatalog } from '../js/product-data.js';
import { guidesFor, modelGuide } from '../js/model-guide.js';

const projects = ['HnE(BR)', 'HnE(ST)', 'IHC(HER2)', 'IHC(ER,PR)', 'IHC(KI-67)',
    'IHC(PD-L1)', 'pd-l1_br_mssfc5z7', 'custom'].map(path => ({
    path, info: { project_ai_enabled: true, project_ai_tasks: [{ model: 'VS IHC' }] },
}));
const cards = reviewCatalog(projects);
const card = family => cards.find(item => item.family === family);

test('IHC guide follows the active marker and the catalog lists available markers', () => {
    const ihc = card('Quanti IHC');
    assert.equal(guidesFor(ihc).length, 3);
    const er = modelGuide(ihc, 'IHC(ER,PR)');
    assert.match(er, /Allred/);
    assert.match(er, /Illustrative example/);
    assert.doesNotMatch(er, /Ki-67|HER2/);
    assert.equal(modelGuide(ihc, 'missing'), '');
    assert.equal(guidesFor(reviewCatalog(projects.slice(2, 3))[0]).length, 1);
});

test('H&E guides distinguish breast sTILs and organ-specific tumor maps', () => {
    assert.match(modelGuide(card('Quanti HE'), 'HnE(BR)'), /sTILs/);
    assert.doesNotMatch(modelGuide(card('Quanti HE'), 'HnE(ST)'), /sTILs/);
    assert.match(modelGuide(cards.find(c => c.precise === 'Stomach')), /Diffuse/);
    assert.match(modelGuide(cards.find(c => c.precise === 'Breast')), /In situ/);
});

test('CPS applies to both PD-L1 collections and shared IHC slides use a separate image guide', () => {
    const pd = cards.filter(c => c.family === 'Quanti PD-L1');
    assert.equal(pd.length, 1);
    assert.deepEqual(pd[0].datasets.map(d => d.label), ['Stomach', 'Breast']);
    for (const item of pd) assert.match(modelGuide(item), /viable tumor cells/);
    assert.match(modelGuide(card('Virtual Stain'), 'IHC(HER2)'), /virtual H&amp;E/i);
    assert.equal(modelGuide(card('Projects')), '');
});
