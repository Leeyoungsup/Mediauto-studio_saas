import { readLegend, displayLegend } from './review-legend.js?v=20261229-classes';
import { authFetch } from './project-session.js?v=20261229-pdl1-group';
import { loadProductCover } from './product-cover.js?v=20261229-review';

const fields = {
    'pd-l1_br_mssfc5z7': ['pd-breast', 'Breast CPS · Test B'],
    'IHC(PD-L1)': ['pd-stomach', 'Stomach CPS · Test C'],
    'HnE(BR)': ['he-breast', 'Breast H&E'],
    'HnE(ST)': ['he-stomach', 'Stomach H&E'],
    'IHC(HER2)': ['her2', 'HER2'],
    'IHC(ER,PR)': ['er-pr', 'ER / PR'],
    'IHC(KI-67)': ['ki67', 'Ki-67'],
};

export function exampleFor(card, path) {
    if (card.precise) return ['precise-' + card.precise.toLowerCase(), card.precise + ' H&E', 'Tissue classes'];
    if (!Object.hasOwn(fields, path)) return null;
    const [key, title] = fields[path];
    return card.shared ? ['vs-' + key, title + ' · IHC', 'Virtual H&E'] : fields[path];
}

async function readImage(pair, side, signal) {
    const response = await authFetch(`/slides/review-snapshot/${pair}/${side}`, { signal });
    if (!response?.ok) throw new Error('Unavailable comparison');
    const blob = await response.blob();
    const legend = side === 'after' ? readLegend(await blob.arrayBuffer()) : [];
    const url = URL.createObjectURL(blob);
    try {
        const img = new Image();
        img.src = url;
        img.alt = side === 'before' ? 'Original tissue' : 'AI result';
        await img.decode();
        if (img.naturalWidth !== 1600 || img.naturalHeight !== 1000) throw new Error('Unexpected dimensions');
        return { img, legend };
    } finally {
        URL.revokeObjectURL(url);
    }
}

export function readComparison(key, view, signal) {
    return Promise.all(['before', 'after'].map(side => readImage(key + '-' + view, side, signal)));
}

let currentRequest;

export function mountComparison(root, card, path, overview) {
    currentRequest?.abort();
    const sample = exampleFor(card, path);
    if (!sample || !root?.isConnected) return;
    const [key, title, result = 'AI detections'] = sample;
    root.innerHTML = `
        <div class="compare-bar"><strong></strong>
            <div role="group" aria-label="Field of view">
                <button data-view="context">Overview</button><button data-view="detail">Detail</button>
            </div>
        </div>
        <div class="compare-progress" aria-hidden="true"></div>
        <div class="compare-stage">
            <div class="compare-layers"></div>
            <div class="compare-controls" hidden>
                <span class="compare-original">Original</span><span class="compare-result"></span>
                <div class="compare-line" aria-hidden="true"><b><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m8 8-4 4 4 4m8-8 4 4-4 4"/></svg></b></div>
                <input type="range" min="0" max="100" value="50" aria-label="Original image percentage">
            </div>
            <span class="compare-status" role="status"></span>
        </div>
        <ul class="compare-legend" aria-label="Class colors" hidden></ul>
        <div class="compare-caption">
            <span>${card.precise ? 'Class colors blend by probability' : 'Saved result · Drag to compare'}</span><button type="button">Reset split</button>
        </div>`;
    const find = selector => root.querySelector(selector);
    find('.compare-bar strong').textContent = title;
    find('.compare-result').textContent = result;
    const controls = find('.compare-controls');
    const range = find('input');
    const layers = find('.compare-layers');
    const legend = find('.compare-legend');
    const status = find('.compare-status');
    const reset = find('.compare-caption button');
    const buttons = root.querySelectorAll('[data-view]');
    function split(value) {
        range.value = value;
        range.setAttribute('aria-valuetext', `${value}% original, ${100 - value}% AI result`);
        root.style.setProperty('--split', value + '%');
    }
    range.addEventListener('input', () => split(range.value));
    reset.addEventListener('click', () => split(50));

    async function show(view, prepared) {
        currentRequest?.abort();
        currentRequest = new AbortController();
        const { signal } = currentRequest;
        buttons.forEach(button => button.setAttribute('aria-pressed', button.dataset.view === view));
        status.textContent = 'Loading comparison…';
        controls.hidden = reset.disabled = true;
        layers.replaceChildren();
        displayLegend(legend, []);
        split(50);
        try {
            const images = prepared || await readComparison(key, view, signal);
            if (signal.aborted) return;
            layers.replaceChildren(...images.map(image => image.img));
            displayLegend(legend, images[1].legend);
            controls.hidden = reset.disabled = false;
            status.textContent = '';
        } catch {
            if (signal.aborted) return;
            const url = await loadProductCover(path);
            if (signal.aborted) return;
            if (url) {
                const image = new Image();
                image.alt = 'Original slide';
                image.src = url;
                layers.replaceChildren(image);
            }
            status.textContent = url ? 'Original slide only · Comparison unavailable' : 'Comparison unavailable';
        }
    }
    buttons.forEach(button => button.addEventListener('click', () => show(button.dataset.view)));
    show('context', overview);
}
