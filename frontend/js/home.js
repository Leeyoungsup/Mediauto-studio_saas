import { showReviewProducts } from './review-home.js?v=20261229-review';
import { isAnnotationPath } from './product-data.js?v=20261229-catalog';
import { esc as _esc } from './common-utils.js?v=20261204-folder-icon';
import { startProjectPage, authFetch, fetchProjects } from './project-session.js?v=20261229-catalog';
import { renderProjectDashboardCharts } from './project-charts.js?v=20261229-projects';

const $recentGrid = document.getElementById('recent-grid');
const recentToggle = document.getElementById('recent-toggle');
recentToggle.addEventListener('click', () => {
    const expanded = $recentGrid.classList.toggle('expanded');
    recentToggle.textContent = expanded ? 'Show fewer' : 'Show all';
    recentToggle.setAttribute('aria-expanded', expanded);
});
let _mediaTicket = null;
async function getMediaTicket() {
    if (_mediaTicket && _mediaTicket.int_exp - Math.floor(Date.now() / 1000) > 30) {
        return _mediaTicket.str_token;
    }
    try {
        const res = await authFetch('/auth/media-ticket');
        if (res) _mediaTicket = await res.json();
        return _mediaTicket ? _mediaTicket.str_token : '';
    } catch { return ''; }
}

function formatTimeAgo(isoStr) {
    if (!isoStr) return '';
    const dt = new Date(isoStr);
    const diff = Date.now() - dt.getTime();
    const mins = Math.floor(diff / 60000);
    if (mins < 1) return 'just now';
    if (mins < 60) return `${mins}m ago`;
    const hours = Math.floor(mins / 60);
    if (hours < 24) return `${hours}h ago`;
    const days = Math.floor(hours / 24);
    if (days < 30) return `${days}d ago`;
    return dt.toLocaleDateString('ko-KR');
}

function formatSize(bytes) {
    if (!bytes) return '';
    const mb = bytes / (1024 * 1024);
    if (mb >= 1024) return (mb / 1024).toFixed(1) + ' GB';
    return mb.toFixed(1) + ' MB';
}

function statusBadge(status) {
    if (!status) return '';
    const labels = {
        done: 'Done', in_progress: 'In Progress',
        pending: 'Pending', flagged: 'Flagged',
    };
    if (!Object.prototype.hasOwnProperty.call(labels, status)) return '';
    return `<span class="badge-status badge-status-${status}">${labels[status]}</span>`;
}

function _buildThumbUrl(filename, relPath, token) {
    return `/api/slides/thumbnail-by-name?filename=${encodeURIComponent(filename)}&path=${encodeURIComponent(relPath || '')}&size=300&mt=${token}`;
}

function recentSlideOpenPage(slide) {
    const page = slide?.last_opened_page;
    if (page === 'ai' || page === 'tissue-annotation' || page === 'cell-annotation') return page;
    if (page === 'annotation') return 'tissue-annotation';
    return 'tissue-annotation';
}

function recentSlidePageMeta(page) {
    if (page === 'ai') return { label: 'AI', cls: 'page-ai' };
    if (page === 'cell-annotation') return { label: 'Cell Annotation', cls: 'page-cell' };
    return { label: 'Tissue Annotation', cls: 'page-tissue' };
}

function renderRecentCard(slide, mediaToken) {
    const card = document.createElement('a');
    card.className = 'recent-card';
    const openPage = recentSlideOpenPage(slide);
    const pageMeta = recentSlidePageMeta(openPage);
    card.href = `/${openPage}?slide=${encodeURIComponent(slide.filename)}&path=${encodeURIComponent(slide.rel_path || '')}`;

    const thumbUrl = _buildThumbUrl(slide.filename, slide.rel_path, mediaToken);

    card.innerHTML = `
        <div class="recent-card-thumb">
            <img src="${thumbUrl}" alt="" loading="lazy">
        </div>
        <div class="recent-card-body">
            <div class="recent-card-name" title="${_esc(slide.filename)}">${_esc(slide.filename)}</div>
            <div class="recent-card-path">${_esc(slide.rel_path || 'Root')} · ${formatSize(slide.size_bytes)}</div>
        </div>
        <div class="recent-card-meta">
            <span class="recent-page-badge ${pageMeta.cls}">${_esc(pageMeta.label)}</span>
            ${statusBadge(slide.status)}
            <span style="margin-left:auto">${formatTimeAgo(slide.last_opened_at)}</span>
        </div>
    `;


    const img = card.querySelector('img');
    if (img) {
        let bool_retried = false;
        img.addEventListener('error', async () => {
            if (bool_retried) return;
            bool_retried = true;
            const str_new_token = await getMediaTicket();
            if (str_new_token && str_new_token !== mediaToken) {
                img.src = _buildThumbUrl(slide.filename, slide.rel_path, str_new_token);
            }
        });
    }
    return card;
}

async function loadDashboard() {
    try {
        const res = await authFetch('/slides/dashboard');
        if (!res) return;
        const data = await res.json();

        const recent = (data.recent_slides || []).filter(slide => !isAnnotationPath(slide.rel_path));
        recentToggle.hidden = recent.length <= 4;
        $recentGrid.innerHTML = '';
        if (recent.length === 0) {
            $recentGrid.innerHTML = '<div class="recent-empty">No recently opened slides</div>';
        } else {
            const mt = await getMediaTicket();
            for (const slide of recent) {
                $recentGrid.appendChild(renderRecentCard(slide, mt));
            }
        }
    } catch (err) {
        console.error('[Dashboard]', err);
        $recentGrid.innerHTML = '<div class="recent-empty">Failed to load dashboard data</div>';
    }
}

async function loadProducts() {
    try {
        const projects = await fetchProjects();
        renderProjectDashboardCharts(projects);
        showReviewProducts(projects);
    } catch {
        document.getElementById('review-feature').textContent = 'Failed to load products';
        document.getElementById('project-dashboard-charts').textContent = 'Failed to load projects';
    }
}

const user = startProjectPage('home');
if (user) {
    const upload = document.getElementById('quick-upload');
    upload.hidden = user.str_role === 'viewer';
    upload.addEventListener('click', () => {
        window.open('/upload', 'upload_popup', 'width=560,height=640,resizable=yes,scrollbars=yes');
    });
    const refresh = () => {
        loadDashboard();
        loadProducts();
    };
    window.addEventListener('message', event => {
        if (event.data?.type === 'upload-complete') refresh();
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted) refresh();
    });
    refresh();
}
