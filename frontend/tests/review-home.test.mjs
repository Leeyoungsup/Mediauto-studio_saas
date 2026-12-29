import assert from 'node:assert/strict';
import test from 'node:test';

test('home restores the product and collection and keeps slide identifiers out of feedback', async t => {
    const nodes = new Map();
    function byId(id) {
        if (!nodes.has(id)) nodes.set(id, {
            value: '', dataset: {}, setAttribute() {},
            addEventListener(type, fn) { this[type] = fn; },
            querySelectorAll: () => [],
            querySelector: () => ({ isConnected: false }),
            showModal() { this.open = true; },
        });
        return nodes.get(id);
    }
    const selection = { product: 'Quanti PD-L1', path: 'pd-l1_br_mssfc5z7' };
    let copied = '';
    const submissions = [];
    const globals = {
        document: { getElementById: byId, hidden: true, addEventListener() {} },
        localStorage: { getItem: () => 'test' },
        sessionStorage: {
            getItem: () => JSON.stringify({ ...selection, product: 'Quanti Breast PDL1' }),
            setItem: (_key, value) => assert.deepEqual(JSON.parse(value), selection),
        },
        navigator: { clipboard: { writeText: text => { copied = text; } } },
        fetch: async (path, options) => {
            if (path !== '/api/feedback') return { ok: false };
            submissions.push(options);
            return { status: submissions.length === 1 ? 500 : 201 };
        },
    };
    for (const [key, value] of Object.entries(globals)) {
        const original = Object.getOwnPropertyDescriptor(globalThis, key);
        Object.defineProperty(globalThis, key, { configurable: true, value });
        t.after(() => original ? Object.defineProperty(globalThis, key, original) : delete globalThis[key]);
    }
    const { showReviewProducts } = await import('../js/review-home.js');
    showReviewProducts([
        { path: 'dicom_mt8afpnc' }, { path: 'IHC(HER2)' }, { path: 'IHC(PD-L1)' }, { path: 'KP PD-L1(Breast)' },
        { path: selection.path, slide_count: 45 },
    ]);
    assert.doesNotMatch(byId('review-products').innerHTML, /dicom/);
    assert.match(byId('review-feature').innerHTML, /pd-l1_br_mssfc5z7/);
    assert.match(byId('review-feature').innerHTML, /45 slides/);
    byId('open-feedback').click();
    assert.equal(byId('feedback-product').value, selection.product);
    byId('feedback-topic').value = 'Usability';
    byId('feedback-note').value = 'Review text';
    await byId('copy-feedback').click();
    assert.equal(copied, 'MeDIAuto AI · Quanti PD-L1 · Usability\n\nReview text');
    const submit = () => byId('feedback-form').submit({ preventDefault() {} });
    await submit();
    assert.equal(byId('feedback-note').value, 'Review text');
    assert.match(byId('feedback-status').textContent, /try again/);
    await Promise.all([submit(), submit()]);
    assert.equal(submissions.length, 2);
    assert.equal(submissions[1].method, 'POST');
    assert.deepEqual(JSON.parse(submissions[1].body), {
        product: selection.product, topic: 'Usability', message: 'Review text',
    });
    assert.equal(byId('feedback-note').value, '');
    assert.match(byId('feedback-status').textContent, /Thank you/);
});

test('each collection and model uses its own slide snapshot', async () => {
    const { exampleFor } = await import('../js/review-comparison.js?v=20261229-snapshots');
    assert.equal(exampleFor({precise: "Breast"}, "HnE(BR)")[0], "precise-breast");
    assert.equal(exampleFor({precise: "Stomach"}, "HnE(ST)")[0], "precise-stomach");
    assert.equal(exampleFor({}, 'HnE(BR)')[0], 'he-breast');
    assert.equal(exampleFor({}, 'HnE(ST)')[0], 'he-stomach');
    assert.equal(exampleFor({}, 'IHC(ER,PR)')[0], 'er-pr');
    assert.equal(exampleFor({}, 'IHC(KI-67)')[0], 'ki67');
    assert.equal(exampleFor({}, 'IHC(HER2)')[0], 'her2');
    assert.equal(exampleFor({ shared: true }, 'IHC(HER2)')[0], 'vs-her2');
    assert.equal(exampleFor({ annotation: true }, ''), null);
    const pd = { family: 'Quanti PD-L1' };
    assert.equal(exampleFor(pd, 'IHC(PD-L1)')[0], 'pd-stomach');
    assert.equal(exampleFor(pd, 'KP PD-L1(Breast)'), null);
    assert.equal(exampleFor(pd, 'pd-l1_br_mssfc5z7')[0], 'pd-breast');
    assert.equal(exampleFor(pd, 'leica_pd-l1_st_mqkbqqym'), null);
    assert.match(exampleFor(pd, 'pd-l1_br_mssfc5z7')[1], /Test B$/);
    assert.equal(exampleFor({ shared: true }, 'IHC(ER,PR)')[0], 'vs-er-pr');
    assert.equal(exampleFor({ shared: true }, 'IHC(KI-67)')[0], 'vs-ki67');
    assert.equal(exampleFor({}, 'new-project'), null);
});

test('Home cycles through marker overviews, skips missing previews and pauses for interaction', async t => {
    const nodes = new Map();
    function byId(id) {
        if (!nodes.has(id)) nodes.set(id, {
            dataset: {}, setAttribute() {}, animate() {},
            addEventListener(type, fn) { this[type] = fn; },
            querySelectorAll: () => [], querySelector: () => null,
        });
        return nodes.get(id);
    }
    const requests = [];
    let advance, delay, timerId = 0;
    const events = {};
    const globals = {
        document: { getElementById: byId, addEventListener(type, fn) { events[type] = fn; } },
        localStorage: { getItem: () => "test" },
        setTimeout(fn, ms) { delay = ms; advance = fn; return ++timerId; },
        clearTimeout() { advance = null; },
        Image: class { naturalWidth = 1600; naturalHeight = 1000; async decode() {} },
        fetch: async path => {
            requests.push(path);
            return new Response('', { status: path.includes('pd-breast') ? 404 : 200 });
        },
    };
    for (const [key, value] of Object.entries(globals)) {
        const original = Object.getOwnPropertyDescriptor(globalThis, key);
        Object.defineProperty(globalThis, key, { configurable: true, value });
        t.after(() => original ? Object.defineProperty(globalThis, key, original) : delete globalThis[key]);
    }
    const { showReviewProducts } = await import('../js/review-home.js?playback-test');
    showReviewProducts(['IHC(KI-67)', 'IHC(ER,PR)', 'IHC(HER2)', 'IHC(PD-L1)', 'pd-l1_br_mssfc5z7']
        .map(path => ({ path })));
    const feature = byId('review-feature');
    assert.match(feature.innerHTML, /HER2 · Membrane/);
    for (const expected of [/Allred score/, /Labeling index/, /Quanti PD-L1/, /HER2 · Membrane/]) {
        await advance();
        assert.match(feature.innerHTML, expected);
    }
    assert.equal(requests.length, 10);
    assert.ok(requests.every(url => url.includes('-context/')));
    assert.equal(delay, 7000);
    feature.focusin();
    assert.equal(delay, 10000);
    const pausedTimer = timerId;
    events.pointermove();
    assert.ok(timerId > pausedTimer);
    events.pointerdown();
    feature.pointerdown();
    assert.equal(advance, null);
    events.pointerup();
    assert.equal(delay, 10000);
    document.hidden = true;
    events.visibilitychange();
    assert.equal(advance, null);
    document.hidden = false;
    events.visibilitychange();
    assert.equal(delay, 10000);
    await advance();
    assert.match(feature.innerHTML, /Allred score/);
    assert.match(feature.innerHTML, /boundary between 0\+ and 1\+/);
    assert.equal(delay, 7000);
    feature.input();
    assert.equal(delay, 10000);
    await advance();
    assert.match(feature.innerHTML, /Each positive nucleus counts once/);
    assert.equal(delay, 7000);
    assert.equal(typeof advance, 'function');
    showReviewProducts([{ path: 'IHC(HER2)' }]);
    assert.equal(advance, null);
    assert.match(feature.innerHTML, /HER2 grades membrane staining/);
    assert.doesNotMatch(feature.innerHTML, /Quantify four breast markers/);
});
