import { authFetch } from './project-session.js?v=20261229-pdl1-group';
import { modelGuide } from './model-guide.js?v=20261229-scores';
import { categories, reviewCatalog, collectionUrl } from './product-data.js?v=20261229-pdl1-group';
import { mountComparison, exampleFor, readComparison } from './review-comparison.js?v=20261229-play';
import { esc } from './common-utils.js?v=20261204-folder-icon';

const byId = id => document.getElementById(id);
const groups = byId('review-categories');
const tabs = byId('review-products');
const feature = byId('review-feature');
const dialog = byId('feedback-dialog');
const product = byId('feedback-product');
const note = byId('feedback-note');
const status = byId('feedback-status');
let catalog = [];
let cards = [];
const picker = byId('review-picker');
picker.addEventListener('change', () => selectProduct(picker.selectedIndex));
const selectionKey = 'home-review-selection';
let selection = {};
try { selection = JSON.parse(sessionStorage.getItem(selectionKey)) || {}; } catch { /* Storage unavailable */ }

const playback = byId('review-playback');
const reducedMotion = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)');
let playing = !reducedMotion?.matches;
let playlist = [];
let position = -1;
let resumeOnIdle = false;
let pointerHeld = false;
let timer;
let pending;

function updatePlaybackControls() {
    playback.hidden = playlist.length < 2 || position < 0;
    playback.textContent = playing ? 'Pause' : 'Play';
    playback.setAttribute('aria-label', playing ? 'Pause slideshow' : 'Play slideshow');
    playback.dataset.playing = String(playing);
    feature.setAttribute('aria-live', playing && !playback.hidden ? 'off' : 'polite');
    playback.title = !playing && resumeOnIdle ? 'Resumes after 10 seconds of inactivity' : '';
}

function resetIdleTimer() {
    if (playing || !resumeOnIdle) return;
    clearTimeout(timer);
    if (pointerHeld || playback.hidden || document.hidden || dialog.open) return;
    timer = setTimeout(() => {
        // Advance immediately, without adding a second seven-second wait.
        playing = true;
        resumeOnIdle = false;
        updatePlaybackControls();
        return advance();
    }, 10000);
}

function schedule() {
    clearTimeout(timer);
    pending?.abort();
    updatePlaybackControls();
    if (playing && !playback.hidden && !document.hidden && !dialog.open) {
        timer = setTimeout(advance, 7000);
    } else {
        resetIdleTimer();
    }
}

// Keep the controls and unchanged product copy steady when only the marker changes.
function transitionText(productChanged) {
    return feature.querySelectorAll(productChanged
        ? '.review-copy, .compare-bar strong, .compare-legend'
        : '.model-guide, .review-start, .compare-bar strong, .compare-legend');
}

async function transitionTo(next, images, signal) {
    const productChanged = next.card.title !== selection.product;
    const previous = feature.querySelector('.compare-layers');
    if (!previous || reducedMotion?.matches) {
        showCategory(next.card.category, { ...next, images });
        return;
    }

    const outgoing = Array.from(transitionText(productChanged), node =>
        node.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 240, easing: 'ease-in', fill: 'forwards' }));
    signal.addEventListener('abort', () => outgoing.forEach(animation => animation.cancel()), { once: true });
    await Promise.allSettled(outgoing.map(animation => animation.finished));
    if (signal.aborted) return;

    showCategory(next.card.category, { ...next, images });
    // Fade the old, already decoded pair over the new one without dimming the slide
    // or scaling tissue. The split handle and labels stay above both layers.
    const layers = feature.querySelector('.compare-layers');
    previous.className = 'compare-previous';
    previous.setAttribute('aria-hidden', 'true');
    layers.after(previous);
    const fade = previous.animate([{ opacity: 1 }, { opacity: 0 }], {
        duration: 1150, easing: 'cubic-bezier(.4, 0, .2, 1)', fill: 'forwards',
    });
    const remove = () => previous.remove();
    fade.finished.then(remove, remove);
    for (const node of transitionText(productChanged)) {
        node.animate([{ opacity: 0, transform: 'translateY(5px)' }, { opacity: 1, transform: 'none' }],
            { duration: 900, easing: 'cubic-bezier(.22, 1, .36, 1)' });
    }
}

async function advance() {
    // Keep the current pair visible until both images in the next pair have decoded.
    pending = new AbortController();
    const { signal } = pending;
    for (let step = 1; step < playlist.length; step++) {
        const next = playlist[(position + step) % playlist.length];
        let images;
        try {
            images = await readComparison(next.key, 'context', signal);
        } catch {
            if (signal.aborted) return;
            continue;
        }
        if (signal.aborted) return;
        await transitionTo(next, images, signal);
        return;
    }
    pause(false);
}

function pause(temporary = true) {
    feature.querySelector('.compare-previous')?.remove();
    playing = false;
    resumeOnIdle = temporary && !reducedMotion?.matches;
    schedule();
}

playback.addEventListener('click', () => {
    if (playing) return pause();
    playing = true;
    resumeOnIdle = false;
    const detail = feature.querySelector('[data-view="detail"][aria-pressed="true"]');
    if (detail) feature.querySelector('[data-view="context"]').click();
    schedule();
});
feature.addEventListener('pointerdown', () => pause());
feature.addEventListener('focusin', () => pause());
feature.addEventListener('input', () => pause());
document.addEventListener('pointerdown', () => {
    pointerHeld = true;
    resetIdleTimer();
}, true);
for (const type of ['pointerup', 'pointercancel']) {
    document.addEventListener(type, () => {
        pointerHeld = false;
        resetIdleTimer();
    }, true);
}
for (const type of ['pointermove', 'keydown', 'wheel', 'scroll']) {
    document.addEventListener(type, resetIdleTimer, { passive: true, capture: true });
}
dialog.addEventListener('close', schedule);
document.addEventListener('visibilitychange', () => {
    pointerHeld = false;
    schedule();
});
reducedMotion?.addEventListener('change', event => { if (event.matches) pause(); });

function selectDataset(card, index, images) {
    const { path, project } = card.datasets[index];
    selection = { product: card.title, path };
    position = playlist.findIndex(item => item.card === card && item.index === index);
    if (!images) {
        try { sessionStorage.setItem(selectionKey, JSON.stringify(selection)); } catch { /* Optional */ }
    }
    const count = Number(project.slide_count || 0);
    const choices = card.datasets.map((dataset, i) =>
        `<button data-choice="${i}" aria-pressed="${i === index}">${esc(dataset.label || 'Slides')}</button>`).join('');
    const action = `<a href="${collectionUrl(card, path)}" class="review-primary">Open collection →</a>
           <span>${count} slide${count === 1 ? '' : 's'}</span>`;
    feature.innerHTML = `<div class="review-copy">
        <div class="review-kicker">${esc(card.category)} · Interactive review</div>
        <h1>${esc(card.title)}</h1>
        <p>${esc(card.summary)}</p>
        ${card.review ? `<p class="focus-note"><strong>Review focus</strong> ${esc(card.review)}</p>` : ''}
        ${card.datasets.length > 1 ? `<div class="review-choices" role="group" aria-label="Slide collection">${choices}</div>` : ''}
        ${modelGuide(card, path)}
        <div class="review-start">${action}</div>
    </div>
    <div class="comparison">No comparison available for this project.</div>`;
    mountComparison(feature.querySelector('.comparison'), card, path, images);
    schedule();
    feature.querySelectorAll('[data-choice]').forEach(button => {
        button.addEventListener('click', () => {
            selectDataset(card, Number(button.dataset.choice));
            feature.querySelector('[aria-pressed=true]').focus({ preventScroll: true });
        });
    });
}

function selectProduct(index, dataset = 0, images) {
    tabs.querySelectorAll('button').forEach((button, i) => button.setAttribute('aria-pressed', i === index));
    picker.selectedIndex = index;
    selectDataset(cards[index], dataset, images);
}

function showCategory(category, next) {
    groups.querySelectorAll('button').forEach(btn => btn.setAttribute('aria-pressed', btn.textContent === category));
    cards = catalog.filter(card => card.category === category);
    tabs.hidden = picker.hidden = cards.length < 2;
    picker.innerHTML = cards.map(card => `<option>${esc(card.title)}</option>`).join('');
    picker.disabled = !cards.length;
    tabs.innerHTML = cards.map(card => `<button>${esc(card.title)}</button>`).join('');
    tabs.querySelectorAll('button').forEach((button, index) => {
        button.addEventListener('click', () => selectProduct(index));
    });
    if (!cards.length) {
        position = -1;
        schedule();
        feature.textContent = 'No products are registered in ' + category + ' yet.';
        return;
    }
    if (next) return selectProduct(cards.indexOf(next.card), next.index, next.images);
    const saved = cards.findIndex(card => card.title === selection.product);
    const index = Math.max(0, saved);
    const dataset = cards[index].datasets.findIndex(item => item.path === selection.path);
    selectProduct(index, Math.max(0, dataset));
}

export function showReviewProducts(projects) {
    catalog = reviewCatalog(projects);
    playlist = catalog.flatMap(card => card.datasets.map(({ path }, index) => ({
        card, index, key: exampleFor(card, path)?.[0],
    }))).filter(item => item.key);
    if (['Quanti Breast PDL1', 'Quanti Stomach PDL1'].includes(selection.product)) {
        selection.product = 'Quanti PD-L1';
    }
    groups.innerHTML = categories.map(category => `<button>${category}</button>`).join('');
    groups.querySelectorAll('button').forEach(btn => btn.addEventListener('click', () => showCategory(btn.textContent)));
    const saved = catalog.find(card => card.title === selection.product);
    showCategory(saved?.category || catalog[0]?.category || categories[0]);
}

byId('open-feedback').addEventListener('click', () => {
    if (!note.value) {
        product.innerHTML = '<option>Platform</option>' + catalog.map(card => `<option>${esc(card.title)}</option>`).join('');
        product.value = cards.length ? selection.product : 'Platform';
    }
    status.textContent = '';
    dialog.showModal();
    schedule();
});
byId('close-feedback').addEventListener('click', () => dialog.close());

function draft() {
    const subject = `MeDIAuto AI · ${product.value} · ${byId('feedback-topic').value}`;
    return { subject, body: note.value.trim() };
}

const submit = byId('submit-feedback');
const topic = byId('feedback-topic');
dialog.addEventListener('cancel', event => {
    if (submit.disabled) event.preventDefault();
});
byId('feedback-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const message = note.value.trim();
    if (!message) {
        status.textContent = 'Enter your feedback before submitting.';
        return note.focus();
    }
    const controls = [product, topic, note, submit, byId('close-feedback'), byId('copy-feedback')];
    controls.forEach(control => { control.disabled = true; });
    status.textContent = 'Submitting…';
    try {
        const response = await authFetch('/feedback', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ product: product.value, topic: topic.value, message }),
            signal: AbortSignal.timeout(20000),
        });
        if (response?.status !== 201) throw new Error('Submission failed');
        note.value = '';
        status.textContent = 'Thank you. Your feedback was submitted to the administrators.';
    } catch {
        status.textContent = 'Could not confirm submission. Your text is still here. Please try again.';
    } finally {
        controls.forEach(control => { control.disabled = false; });
    }
});
byId('copy-feedback').addEventListener('click', async () => {
    const { subject, body } = draft();
    if (!body) return note.focus();
    try {
        await navigator.clipboard.writeText(`${subject}\n\n${body}`);
        status.textContent = 'Feedback copied.';
    } catch {
        note.select();
        status.textContent = 'Copy the selected text using your device’s copy command.';
    }
});
