import { buildCatalog } from './product-data.js?v=20261229-wsi';
import { loadProductCover } from './product-cover.js?v=20261229-review';
import { esc } from './common-utils.js?v=20261204-folder-icon';

const byId = id => document.getElementById(id);
const tabs = byId('review-products');
const feature = byId('review-feature');
const dialog = byId('feedback-dialog');
const product = byId('feedback-product');
const note = byId('feedback-note');
const status = byId('feedback-status');
let cards = [];
const picker = byId('review-picker');
picker.addEventListener('change', () => selectProduct(picker.selectedIndex));
const selectionKey = 'home-review-selection';
let selection = {};
try { selection = JSON.parse(sessionStorage.getItem(selectionKey)) || {}; } catch { /* Storage unavailable */ }

function selectDataset(card, index) {
    const { path, label, project } = card.datasets[index];
    selection = { product: card.title, path };
    try { sessionStorage.setItem(selectionKey, JSON.stringify(selection)); } catch { /* Optional */ }
    const count = Number(project.slide_count || 0);
    const choices = card.datasets.map((dataset, i) =>
        `<button data-choice="${i}" aria-pressed="${i === index}">${esc(dataset.label || 'Slides')}</button>`).join('');
    feature.innerHTML = `<div class="review-copy">
        <h2>${esc(card.title)}</h2>
        <p>${esc(card.summary)}</p>
        ${card.review ? `<p class="focus-note"><strong>Review focus</strong> ${esc(card.review)}</p>` : ''}
        ${card.datasets.length > 1 ? `<div class="review-choices" role="group" aria-label="Slide collection">${choices}</div>` : ''}
        <div class="review-start">
            <a href="/ai?path=${encodeURIComponent(path)}" class="review-primary">Open collection →</a>
            <span>${count} slide${count === 1 ? '' : 's'}</span>
        </div>
    </div>
    <div class="review-image">
        <span>${card.review ? 'Loading slide…' : 'No preview available'}</span>
        ${card.review ? `<small>Original slide · ${esc(label)}</small>` : ''}
    </div>`;
    const target = feature.querySelector('.review-image');
    if (card.review) loadProductCover(path).then(url => {
        if (!target.isConnected) return;
        if (!url) {
            target.textContent = 'Preview unavailable';
            return;
        }
        const img = document.createElement('img');
        img.alt = `${card.title} · ${label}`;
        img.src = url;
        target.firstElementChild.replaceWith(img);
    });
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

export function showReviewProducts(projects) {
    cards = buildCatalog(projects);
    picker.innerHTML = cards.map(card => `<option>${esc(card.title)}</option>`).join('');
    picker.disabled = !cards.length;
    tabs.innerHTML = cards.map(card => `<button>${esc(card.title)}</button>`).join('');
    tabs.querySelectorAll('button').forEach((button, index) => {
        button.addEventListener('click', () => selectProduct(index));
    });
    if (!cards.length) {
        feature.textContent = 'No AI products are available yet.';
        return;
    }
    const index = Math.max(0, cards.findIndex(card => card.title === selection.product));
    const dataset = cards[index].datasets.findIndex(item => item.path === selection.path);
    selectProduct(index, Math.max(0, dataset));
}

byId('open-feedback').addEventListener('click', () => {
    if (!note.value) {
        product.innerHTML = '<option>Platform</option>' + cards.map(card => `<option>${esc(card.title)}</option>`).join('');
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

byId('feedback-form').addEventListener('submit', event => {
    event.preventDefault();
    const { subject, body } = draft();
    if (!body) return note.focus();
    location.href = `mailto:yslee@urbancorp.co.kr?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
    status.textContent = 'If your email app did not open, copy your feedback instead.';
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
