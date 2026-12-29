import { authFetch } from './project-session.js?v=20261229-catalog';
import { loadProductCover } from './product-cover.js?v=20261229-review';

const fields = {
    'HnE(BR)': ['he-breast', 'Breast H&E'],
    'HnE(ST)': ['he-stomach', 'Stomach H&E'],
    'IHC(HER2)': ['her2', 'HER2'],
    'IHC(ER,PR)': ['er-pr', 'ER / PR'],
    'IHC(KI-67)': ['ki67', 'Ki-67'],
};

export function exampleFor(card, path) {
    if (card.annotation) return ['ai-assistance', 'Cell annotation', 'Suggested labels'];
    if (card.shared) return ['virtual-he', 'IHC · Shared example', 'Virtual H&E'];
    if (card.family === 'Quanti PD-L1') return ['pdl1', 'PD-L1 CPS · Shared example'];
    return Object.hasOwn(fields, path) ? fields[path] : null;
}

async function readImage(pair, side, signal) {
    const response = await authFetch(`/slides/review-example/${pair}/${side}`, { signal });
    if (!response?.ok) throw new Error('Unavailable comparison');
    const url = URL.createObjectURL(await response.blob());
    try {
        const img = new Image();
        img.src = url;
        img.alt = side === 'before' ? 'Original tissue' : 'AI result';
        await img.decode();
        if (img.naturalWidth !== 1600 || img.naturalHeight !== 1000) throw new Error('Unexpected dimensions');
        return img;
    } finally {
        URL.revokeObjectURL(url);
    }
}

let currentRequest;

export function mountComparison(root, card, path) {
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
        <div class="compare-stage">
            <div class="compare-layers"></div>
            <div class="compare-controls" hidden>
                <span class="compare-original">Original</span><span class="compare-result"></span>
                <div class="compare-line" aria-hidden="true"><b>‹ ›</b></div>
                <input type="range" min="0" max="100" value="50" aria-label="Original image percentage">
            </div>
            <span class="compare-status" role="status"></span>
        </div>
        <div class="compare-caption">
            <span>Recorded example · Drag to compare</span><button type="button">Reset split</button>
        </div>`;
    const find = selector => root.querySelector(selector);
    find('.compare-bar strong').textContent = title;
    find('.compare-result').textContent = result;
    const controls = find('.compare-controls');
    const range = find('input');
    const layers = find('.compare-layers');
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

    async function show(view) {
        currentRequest?.abort();
        currentRequest = new AbortController();
        const { signal } = currentRequest;
        buttons.forEach(button => button.setAttribute('aria-pressed', button.dataset.view === view));
        status.textContent = 'Loading comparison…';
        controls.hidden = reset.disabled = true;
        layers.replaceChildren();
        split(50);
        try {
            const pair = key + '-' + view;
            const images = await Promise.all(['before', 'after'].map(side => readImage(pair, side, signal)));
            if (signal.aborted) return;
            layers.replaceChildren(...images);
            controls.hidden = reset.disabled = false;
            status.textContent = '';
        } catch {
            if (signal.aborted) return;
            const url = card.annotation ? null : await loadProductCover(path);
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
    show('context');
}
