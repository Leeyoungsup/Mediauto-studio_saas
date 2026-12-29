import assert from 'node:assert/strict';
import test from 'node:test';

test('home restores the product and collection and keeps slide identifiers out of feedback', async t => {
    const nodes = new Map();
    function byId(id) {
        if (!nodes.has(id)) nodes.set(id, {
            value: '',
            addEventListener(type, fn) { this[type] = fn; },
            querySelectorAll: () => [],
            querySelector: () => ({ isConnected: false }),
            showModal() { this.open = true; },
        });
        return nodes.get(id);
    }
    const selection = { product: 'Quanti Breast PDL1', path: 'KP PD-L1(Breast)' };
    let copied = '';
    const globals = {
        document: { getElementById: byId },
        localStorage: { getItem: () => 'test' },
        sessionStorage: {
            getItem: () => JSON.stringify(selection),
            setItem: (_key, value) => assert.deepEqual(JSON.parse(value), selection),
        },
        navigator: { clipboard: { writeText: text => { copied = text; } } },
        fetch: async () => ({ ok: false }),
    };
    for (const [key, value] of Object.entries(globals)) {
        const original = Object.getOwnPropertyDescriptor(globalThis, key);
        Object.defineProperty(globalThis, key, { configurable: true, value });
        t.after(() => original ? Object.defineProperty(globalThis, key, original) : delete globalThis[key]);
    }
    const { showReviewProducts } = await import('../js/review-home.js');
    showReviewProducts([
        { path: 'dicom_mt8afpnc' }, { path: 'IHC(HER2)' }, { path: 'pd-l1_br_mssfc5z7' },
        { path: selection.path, slide_count: 45 },
    ]);
    assert.doesNotMatch(byId('review-products').innerHTML, /dicom/);
    assert.match(byId('review-feature').innerHTML, /KP%20PD-L1\(Breast\)/);
    assert.match(byId('review-feature').innerHTML, /45 slides/);
    byId('open-feedback').click();
    assert.equal(byId('feedback-product').value, selection.product);
    byId('feedback-topic').value = 'Usability';
    byId('feedback-note').value = 'Review text';
    await byId('copy-feedback').click();
    assert.equal(copied, 'MeDIAuto AI · Quanti Breast PDL1 · Usability\n\nReview text');
});
