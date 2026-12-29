import { esc as _esc } from './common-utils.js?v=20261204-folder-icon';
const $projectDashboardCharts = document.getElementById('project-dashboard-charts');

const PROJECT_CHART_COLORS = [
    '#67b7dc', '#6794dc', '#6771dc', '#8067dc', '#a367dc',
    '#c767dc', '#dc67ce', '#dc67ab', '#dc6788', '#dc6967',
    '#dc8c67', '#dcb167',
];

function projectDisplayName(project) {
    const info = project?.info || {};
    return info.title || project?.name || project?.path || 'Untitled';
}

function normalizeChartEntries(items, maxItems = 10) {
    const total = items.reduce((sum, item) => sum + item.value, 0);
    const sorted = items
        .filter(item => item.value > 0)
        .sort((a, b) => b.value - a.value);
    if (sorted.length <= maxItems) return { entries: sorted, total };
    const head = sorted.slice(0, maxItems - 1);
    const otherValue = sorted.slice(maxItems - 1).reduce((sum, item) => sum + item.value, 0);
    return { entries: [...head, { name: 'Others', value: otherValue }], total };
}

function renderDonutSegments(entries, total) {
    if (!total || !entries.length) return '';
    let cursor = 0;
    return entries.map((entry, index) => {
        const start = cursor;
        const share = (entry.value / total) * 100;
        const end = cursor + share;
        cursor = end;
        const color = PROJECT_CHART_COLORS[index % PROJECT_CHART_COLORS.length];
        const tooltip = `${entry.name} ${entry.value.toLocaleString()} slides (${share.toFixed(1)}%)`;
        return `
            <circle
                class="project-donut-segment"
                cx="120"
                cy="120"
                r="84"
                pathLength="100"
                fill="none"
                stroke="${color}"
                stroke-width="46"
                stroke-dasharray="${share.toFixed(3)} ${Math.max(0, 100 - share).toFixed(3)}"
                stroke-dashoffset="${(-start).toFixed(3)}"
                data-color="${_esc(color)}"
                data-tooltip="${_esc(tooltip)}"
                aria-label="${_esc(tooltip)}"
                tabindex="0"
            ></circle>
        `;
    }).join('');
}

function readableTextColor(hexColor) {
    const hex = String(hexColor || '').replace('#', '');
    if (!/^[0-9a-f]{6}$/i.test(hex)) return '#07142d';
    const r = parseInt(hex.slice(0, 2), 16);
    const g = parseInt(hex.slice(2, 4), 16);
    const b = parseInt(hex.slice(4, 6), 16);
    const luminance = (0.299 * r + 0.587 * g + 0.114 * b);
    return luminance > 150 ? '#07142d' : '#ffffff';
}

function renderDistributionChart(title, items) {
    const { entries, total } = normalizeChartEntries(items);
    if (!total) {
        return `
            <article class="project-chart-card">
                <h3 class="project-chart-title">${_esc(title)}</h3>
                <div class="project-chart-empty">No slide data yet</div>
            </article>
        `;
    }
    return `
        <article class="project-chart-card">
            <h3 class="project-chart-title">${_esc(title)}</h3>
            <div class="project-donut">
                <svg class="project-donut-svg" viewBox="0 0 240 240" role="img" aria-label="${_esc(title)} distribution">
                    <circle class="project-donut-track" cx="120" cy="120" r="84" pathLength="100"></circle>
                    <g transform="rotate(-90 120 120)">
                        ${renderDonutSegments(entries, total)}
                    </g>
                </svg>
                <div class="project-donut-center">
                    <span class="project-donut-label">total</span>
                    <span class="project-donut-value">${total.toLocaleString()}</span>
                </div>
            </div>
            <div class="project-chart-tooltip" role="status"></div>
            <div class="project-chart-legend">
                ${entries.map((entry, index) => {
                    const pct = total ? (entry.value / total) * 100 : 0;
                    const color = PROJECT_CHART_COLORS[index % PROJECT_CHART_COLORS.length];
                    return `
                        <div class="project-chart-legend-item" title="${_esc(entry.name)}: ${entry.value} slides (${pct.toFixed(1)}%)">
                            <span class="project-chart-swatch" style="background:${color}"></span>
                            <span class="project-chart-name">${_esc(entry.name)}</span>
                            <span class="project-chart-value">${entry.value.toLocaleString()} (${pct.toFixed(1)}%)</span>
                        </div>
                    `;
                }).join('')}
            </div>
        </article>
    `;
}

function bindProjectChartTooltips() {
    if (!$projectDashboardCharts) return;
    $projectDashboardCharts.querySelectorAll('.project-chart-card').forEach(card => {
        const tooltip = card.querySelector('.project-chart-tooltip');
        if (!tooltip) return;

        const showTooltip = (target, event) => {
            const text = target.dataset.tooltip;
            if (!text) return;
            tooltip.textContent = text;
            const color = target.dataset.color || '#7fa8ed';
            tooltip.style.setProperty('--tooltip-bg', color);
            tooltip.style.setProperty('--tooltip-fg', readableTextColor(color));
            tooltip.classList.add('visible');
            const rect = card.getBoundingClientRect();
            const pointer = Number.isFinite(event?.clientX)
                ? event
                : { clientX: rect.left + 130, clientY: rect.top + 130 };
            moveTooltip(pointer);
        };
        const moveTooltip = (event) => {
            const rect = card.getBoundingClientRect();
            const x = Math.min(Math.max(event.clientX - rect.left + 14, 12), rect.width - tooltip.offsetWidth - 12);
            const y = Math.min(Math.max(event.clientY - rect.top - 42, 12), rect.height - tooltip.offsetHeight - 12);
            tooltip.style.left = `${x}px`;
            tooltip.style.top = `${y}px`;
        };
        const hideTooltip = () => {
            tooltip.classList.remove('visible');
        };

        card.querySelectorAll('.project-donut-segment').forEach(segment => {
            segment.addEventListener('mouseenter', event => showTooltip(segment, event));
            segment.addEventListener('mousemove', moveTooltip);
            segment.addEventListener('mouseleave', hideTooltip);
            segment.addEventListener('focus', event => showTooltip(segment, event));
            segment.addEventListener('blur', hideTooltip);
        });
    });
}

export function renderProjectDashboardCharts(projects = []) {
    if (!$projectDashboardCharts) return;
    const projectItems = projects.map(project => ({
        name: projectDisplayName(project),
        value: Number(project.slide_count || 0),
    }));
    const hospitalMap = new Map();
    for (const project of projects) {
        const info = project.info || {};
        const hospital = String(info.institution || 'Unspecified').trim() || 'Unspecified';
        hospitalMap.set(hospital, (hospitalMap.get(hospital) || 0) + Number(project.slide_count || 0));
    }
    const hospitalItems = [...hospitalMap.entries()].map(([name, value]) => ({ name, value }));
    if (!projectItems.some(item => item.value > 0) && !hospitalItems.some(item => item.value > 0)) {
        $projectDashboardCharts.innerHTML = '<div class="project-chart-empty">No project slide data yet</div>';
        return;
    }
    $projectDashboardCharts.innerHTML = [
        renderDistributionChart('Slides By Project', projectItems),
        renderDistributionChart('Slides By Hospital', hospitalItems),
    ].join('');
    bindProjectChartTooltips();
}
