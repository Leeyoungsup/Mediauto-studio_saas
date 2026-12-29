import { authFetch } from './project-session.js?v=20261229-pdl1-group';
import { modelGuide } from './model-guide.js?v=20261229-scores';
import { categories, reviewCatalog, collectionUrl } from './product-data.js?v=20261229-pdl1-group';
import { mountComparison } from './review-comparison.js?v=20261229-pdl1-group';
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

function selectDataset(card, index) {
    const { path, project } = card.datasets[index];
    selection = { product: card.title, path };
    try { sessionStorage.setItem(selectionKey, JSON.stringify(selection)); } catch { /* Optional */ }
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
    mountComparison(feature.querySelector('.comparison'), card, path);
    feature.querySelectorAll('[data-choice]').forEach(button => {
        button.addEventListener('click', () => {
            selectDataset(card, Number(button.dataset.choice));
            feature.querySelector('[aria-pressed=true]').focus({ preventScroll: true });
        });
    });
}

function selectProduct(index, dataset = 0) {
    tabs.querySelectorAll('button').forEach((button, i) => button.setAttribute('aria-pressed', i === index));
    picker.selectedIndex = index;
    selectDataset(cards[index], dataset);
}

function showCategory(category) {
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
        feature.textContent = 'No products are registered in ' + category + ' yet.';
        return;
    }
    const saved = cards.findIndex(card => card.title === selection.product);
    const index = saved >= 0 ? saved : Math.max(0, cards.findIndex(card => card.family === 'Quanti HE'));
    const dataset = cards[index].datasets.findIndex(item => item.path === selection.path);
    selectProduct(index, Math.max(0, dataset));
}

export function showReviewProducts(projects) {
    catalog = reviewCatalog(projects);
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
