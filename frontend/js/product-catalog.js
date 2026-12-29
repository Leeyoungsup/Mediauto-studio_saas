import { modelGuide } from './model-guide.js?v=20261229-scores';
import { categories, reviewCatalog, collectionUrl } from './product-data.js?v=20261229-pdl1-group';
import { esc } from './common-utils.js?v=20261204-folder-icon';
import { exampleFor } from './review-comparison.js?v=20261229-pdl1-group';
import { authFetch } from './project-session.js?v=20261229-pdl1-group';

function cardHtml(card) {
    const { family, title, shared, summary, review, datasets } = card;
    const links = datasets.map(({ path, label, project }) => {
        const count = project.slide_count ?? 0;
        return `<a href="${collectionUrl(card, path)}">
            <strong>${label ? esc(label) : 'Open viewer'}</strong>
            <span>${esc(count)} slide${count === 1 ? '' : 's'}</span><b aria-hidden="true">→</b>
        </a>`;
    }).join('');
    const notes = review ? datasets.map(({ label, project }) => {
        const note = project.info?.description;
        return note ? `<p>${label ? esc(label) + ' · ' : ''}${esc(note)}</p>` : '';
    }).join('') : '';
    const previews = shared ? datasets.slice(-1) : datasets;
    const fields = review ? previews.map(({ path, label }) =>
        `<div class="product-field"><img data-cover="${esc(exampleFor(card, path)[0])}" alt="${esc(label)} tissue" hidden><small>${esc(label)}</small></div>`).join('') : '';
    return `<article class="product-card">
        <div class="product-cover">${fields}<span>${esc(family)}</span></div>
        <div class="product-copy">
            <h2>${esc(title)}</h2>
            <p>${esc(summary)}</p>
            ${review ? `<p class="product-review"><strong>Review focus</strong> ${esc(review)}</p>` : ''}
            ${notes}
            ${modelGuide(card)}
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
    const families = ['All', ...categories];
    let selected = 'All';
    let cards = [];
    toggle.addEventListener('click', () => {
        catalog.hidden = !catalog.hidden;
        management.hidden = !catalog.hidden;
        toggle.textContent = catalog.hidden ? 'Product catalog' : 'Project list';
    });

    function render() {
        filters.innerHTML = families.map(name =>
            `<button aria-pressed="${name === selected}">${esc(name)}</button>`).join('');
        const visible = selected === 'All' ? cards : cards.filter(card => card.category === selected);
        const scope = selected === 'All' ? '' : ` in ${esc(selected)}`;
        grid.innerHTML = visible.map(cardHtml).join('') || `<p>No products are registered${scope} yet.</p>`;
        grid.querySelectorAll('img[data-cover]').forEach(async img => {
            try {
                const response = await authFetch('/slides/review-snapshot/' + img.dataset.cover + '-detail/before');
                if (!response?.ok) throw Error('Unavailable preview');
                const url = URL.createObjectURL(await response.blob());
                try {
                    img.src = url;
                    await img.decode();
                    img.hidden = false;
                } finally {
                    URL.revokeObjectURL(url);
                }
            } catch {
                img.nextElementSibling.textContent += ' · Preview unavailable';
            }
        });
    }
    filters.addEventListener('click', event => {
        if (event.target.tagName !== 'BUTTON') return;
        selected = event.target.textContent;
        render();
        filters.querySelector('[aria-pressed="true"]').focus();
    });
    return projects => {
        cards = reviewCatalog(projects);
        render();
    };
}
