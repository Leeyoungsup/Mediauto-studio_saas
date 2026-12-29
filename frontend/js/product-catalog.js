import { buildCatalog } from './product-data.js?v=20261229-wsi';
import { esc } from './common-utils.js?v=20261204-folder-icon';
import { authFetch } from './project-session.js?v=20261229-catalog';

function cardHtml({ family, title, shared, summary, review, datasets }) {
    const links = datasets.map(({ path, label, project }) => {
        const count = project.slide_count ?? 0;
        return `<a href="/ai?path=${encodeURIComponent(path)}">
            <strong>${label ? esc(label) : 'Open viewer'}</strong>
            <span>${esc(count)} slide${count === 1 ? '' : 's'}</span><b aria-hidden="true">→</b>
        </a>`;
    }).join('');
    const notes = review ? datasets.map(({ label, project }) => {
        const note = project.info?.description;
        return note ? `<p>${label ? esc(label) + ' · ' : ''}${esc(note)}</p>` : '';
    }).join('') : '';
    const fields = review ? (shared ? datasets.slice(-1) : datasets).map(({ path, label }) =>
        `<div class="product-field"><img data-cover="${esc(path)}" alt="${esc(label)} tissue" hidden><small>${esc(label)}</small></div>`).join('') : '';
    return `<article class="product-card">
        <div class="product-cover">${fields}<span>${esc(family)}</span></div>
        <div class="product-copy">
            <h2>${esc(title)}</h2>
            <p>${esc(summary)}</p>
            ${review ? `<p class="product-review"><strong>Review focus</strong> ${esc(review)}</p>` : ''}
            ${notes}
        </div>
        <div class="product-links">${links}</div>
    </article>`;
}

export function createCatalog() {
    const grid = document.getElementById('product-grid');
    const filters = document.getElementById('product-filters');
    const catalog = document.getElementById('product-catalog');
    const management = document.getElementById('project-management');
    const toggle = document.getElementById('product-toggle');
    let selected = 'All';
    let cards = [];
    // Reuse authenticated JPEGs across filters and shared slide collections.
    const previews = new Map();
    async function showPreview(img) {
        const path = img.dataset.cover;
        if (!previews.has(path)) {
            previews.set(path, authFetch('/slides/product-cover?project=' + encodeURIComponent(path))
                .then(res => res?.ok ? res.blob() : null)
                .then(blob => blob?.type === 'image/jpeg' ? URL.createObjectURL(blob) : null)
                .catch(() => null));
        }
        const url = await previews.get(path);
        if (!url) {
            img.nextElementSibling.textContent += ' · Preview unavailable';
            previews.delete(path);
            return;
        }
        img.src = url;
        img.hidden = false;
    }

    toggle.addEventListener('click', () => {
        catalog.hidden = !catalog.hidden;
        management.hidden = !catalog.hidden;
        toggle.textContent = catalog.hidden ? 'Product catalog' : 'Project list';
    });

    function render() {
        const families = ['All', ...new Set(cards.map(card => card.family))];
        if (!families.includes(selected)) selected = 'All';
        filters.innerHTML = families.map(name =>
            `<button aria-pressed="${name === selected}">${esc(name)}</button>`).join('');
        grid.innerHTML = cards.filter(card => selected === 'All' || card.family === selected)
            .map(cardHtml).join('') || '<p>No AI products available.</p>';
        grid.querySelectorAll('img[data-cover]').forEach(showPreview);
    }
    filters.addEventListener('click', event => {
        if (event.target.tagName !== 'BUTTON') return;
        selected = event.target.textContent;
        render();
        filters.querySelector('[aria-pressed="true"]').focus();
    });
    return projects => {
        cards = buildCatalog(projects);
        render();
    };
}
