import { $ } from './common-utils.js?v=20261204-folder-icon';

function projectValue(project, key) {
    const info = project?.info || {};
    if (key === 'name') return info.title || project.name || project.path || '';
    if (key === 'hospital') return info.institution || '';
    if (key === 'owner') return info.owner || '';
    if (key === 'slides') return Number(project.slide_count || 0);
    if (key === 'reviewed') return Number(project.reviewed_count || 0);
    if (key === 'progress') return Number(project.in_progress_count || 0);
    if (key === 'ai') return Number(project.ai_analyzed_count || 0);
    if (key === 'annotation') return Number(project.annotation_count ?? project.reviewed_count ?? 0);
    if (key === 'review') return Number(project.review_count ?? project.termination_count ?? 0);
    if (key === 'termination') return Number(project.termination_count || 0);
    if (key === 'folders') return Number(project.folder_count || 0);
    if (key === 'status') return info.status || 'active';
    return '';
}

// Each workspace supplies its own counts and permission-dependent actions.
export function createProjectGate({ getProjects, metrics, actions, enter, onReady }) {
    const $projectGate = $('#project-gate');
    const $projectGateList = $('#project-gate-list');
    const $projectGateSearch = $('#project-gate-search');
    const $projectGateHospital = $('#project-gate-hospital');
    const $projectGateOwner = $('#project-gate-owner');
    const $projectGateStatus = $('#project-gate-status');
    const $projectGatePageSize = $('#project-gate-page-size');
    const $projectGateAdditional = $('#project-gate-additional');
    const $projectGateExtra = $('#project-gate-extra');
    const $projectGateHasSlides = $('#project-gate-has-slides');
    const $projectGateHasFolders = $('#project-gate-has-folders');
    const $projectGateMinSlides = $('#project-gate-min-slides');
    const $projectGatePager = $('#project-gate-pager');

    let page = 1;
    let sort = { key: 'name', dir: 'asc' };

    function pageSizeValue() {
        const n = parseInt($projectGatePageSize?.value || '30', 10);
        return Number.isFinite(n) && n > 0 ? n : 30;
    }

    function setSelectOptions(selectEl, values, allLabel) {
        if (!selectEl) return;
        const current = selectEl.value;
        selectEl.innerHTML = '';
        const allOpt = document.createElement('option');
        allOpt.value = '';
        allOpt.textContent = allLabel;
        selectEl.appendChild(allOpt);
        for (const value of values) {
            if (!value) continue;
            const opt = document.createElement('option');
            opt.value = value;
            opt.textContent = value;
            selectEl.appendChild(opt);
        }
        selectEl.value = values.includes(current) ? current : '';
    }

    function populateFilters(projects) {
        const hospitals = [...new Set(projects.map(p => (p.info?.institution || '').trim()).filter(Boolean))].sort();
        const owners = [...new Set(projects.map(p => (p.info?.owner || '').trim()).filter(Boolean))].sort();
        const statuses = [...new Set(projects.map(p => (p.info?.status || 'active').trim()).filter(Boolean))].sort();
        setSelectOptions($projectGateHospital, hospitals, 'All hospitals');
        setSelectOptions($projectGateOwner, owners, 'All owners');
        setSelectOptions($projectGateStatus, statuses, 'All status');
    }

    function filteredProjects(projects) {
        const search = ($projectGateSearch?.value || '').trim().toLowerCase();
        const hospital = $projectGateHospital?.value || '';
        const owner = $projectGateOwner?.value || '';
        const status = $projectGateStatus?.value || '';
        const useExtra = !!$projectGateAdditional?.checked;
        const hasSlides = useExtra && !!$projectGateHasSlides?.checked;
        const hasFolders = useExtra && !!$projectGateHasFolders?.checked;
        const minSlidesRaw = useExtra ? parseInt($projectGateMinSlides?.value || '', 10) : NaN;
        const minSlides = Number.isFinite(minSlidesRaw) ? minSlidesRaw : null;

        const filtered = projects.filter((project) => {
            const info = project.info || {};
            const haystack = [
                project.name,
                project.path,
                info.title,
                info.institution,
                info.department,
                info.owner,
                info.status,
                info.description,
            ].filter(Boolean).join(' ').toLowerCase();
            if (search && !haystack.includes(search)) return false;
            if (hospital && info.institution !== hospital) return false;
            if (owner && info.owner !== owner) return false;
            if (status && (info.status || 'active') !== status) return false;
            if (hasSlides && Number(project.slide_count || 0) <= 0) return false;
            if (hasFolders && Number(project.folder_count || 0) <= 0) return false;
            if (minSlides != null && Number(project.slide_count || 0) < minSlides) return false;
            return true;
        });

        const dir = sort.dir === 'desc' ? -1 : 1;
        return filtered.sort((a, b) => {
            const av = projectValue(a, sort.key);
            const bv = projectValue(b, sort.key);
            if (typeof av === 'number' || typeof bv === 'number') {
                return (Number(av || 0) - Number(bv || 0)) * dir;
            }
            return String(av).localeCompare(String(bv), undefined, { numeric: true, sensitivity: 'base' }) * dir;
        });
    }

    function sortBy(key) {
        if (sort.key === key) {
            sort.dir = sort.dir === 'asc' ? 'desc' : 'asc';
        } else {
            sort = {
                key,
                dir: ['slides', 'ai', 'annotation', 'review', 'termination', 'folders'].includes(key) ? 'desc' : 'asc',
            };
        }
        page = 1;
        render(getProjects());
    }

    function renderPager(total, start, end, totalPages) {
        if (!$projectGatePager) return;
        $projectGatePager.innerHTML = '';

        const summary = document.createElement('div');
        summary.className = 'project-gate-pager-summary';
        summary.textContent = total
            ? `Showing ${start} to ${end} of ${total} projects`
            : 'Showing 0 projects';

        const controls = document.createElement('div');
        controls.className = 'project-gate-pager-controls';
        if (!total) {
            $projectGatePager.append(summary);
            return;
        }

        const buttons = [
            { label: '<<', page: 1, disabled: page <= 1 },
            { label: '<', page: page - 1, disabled: page <= 1 },
            { label: String(page), page: page, active: true, disabled: true },
            { label: '>', page: page + 1, disabled: page >= totalPages },
            { label: '>>', page: totalPages, disabled: page >= totalPages },
        ];
        for (const item of buttons) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.textContent = item.label;
            btn.disabled = item.disabled;
            if (item.active) btn.classList.add('active');
            btn.addEventListener('click', () => {
                page = item.page;
                render(getProjects());
            });
            controls.appendChild(btn);
        }

        $projectGatePager.append(controls, summary);
    }

    function refresh() {
        page = 1;
        render(getProjects());
    }

    function render(projects) {
        if (!$projectGateList) return;
        const source = Array.isArray(projects) ? projects : [];
        populateFilters(source);
        const list = filteredProjects(source);
        $projectGateList.innerHTML = '';
        if ($projectGatePager) $projectGatePager.innerHTML = '';

        if (!source.length) {
            const empty = document.createElement('div');
            empty.className = 'project-gate-empty';
            empty.textContent = 'No projects yet. Projects can be created in AI Projects.';
            $projectGateList.appendChild(empty);
            return;
        }

        const header = document.createElement('div');
        header.className = 'project-gate-table-head';
        [
            { label: 'Project', key: 'name' },
            { label: 'Hospital', key: 'hospital' },
            { label: 'Owner', key: 'owner' },
            { label: 'Slides', key: 'slides' },
            ...metrics,
            { label: 'Folders', key: 'folders' },
            { label: 'Status', key: 'status' },
            { label: actions ? 'Actions' : '', key: '' },
        ].forEach((col) => {
            const cell = document.createElement(col.key ? 'button' : 'span');
            if (col.key) {
                cell.type = 'button';
                cell.className = 'project-gate-sort';
                cell.dataset.sortKey = col.key;
                cell.addEventListener('click', () => sortBy(col.key));
            }
            cell.textContent = col.label;
            if (col.key && sort.key === col.key) {
                cell.dataset.sortDir = sort.dir;
            }
            header.appendChild(cell);
        });
        $projectGateList.appendChild(header);

        const pageSize = pageSizeValue();
        const totalPages = Math.max(1, Math.ceil(list.length / pageSize));
        page = Math.max(1, Math.min(page, totalPages));
        const start = (page - 1) * pageSize;
        const paged = list.slice(start, start + pageSize);

        if (!paged.length) {
            const empty = document.createElement('div');
            empty.className = 'project-gate-empty';
            empty.textContent = 'No projects match the current filters.';
            $projectGateList.appendChild(empty);
            renderPager(0, 0, 0, 0);
            return;
        }

        for (const project of paged) {
            const info = project.info || {};
            const path = project.path || project.name || '';
            const title = info.title || project.name || path;

            const row = document.createElement(actions ? 'div' : 'button');
            if (actions) {
                row.setAttribute('role', 'button');
                row.tabIndex = 0;
                row.addEventListener('keydown', event => {
                    if (event.target === row && ['Enter', ' '].includes(event.key)) {
                        event.preventDefault();
                        enter(path);
                    }
                });
            } else {
                row.type = 'button';
            }
            row.className = 'project-gate-row';
            row.dataset.path = path;

            const projectEl = document.createElement('div');
            projectEl.className = 'project-gate-project';

            const titleEl = document.createElement('div');
            titleEl.className = 'project-gate-title';
            titleEl.textContent = title;

            projectEl.append(titleEl);

            const hospitalEl = document.createElement('div');
            hospitalEl.className = 'project-gate-cell';
            hospitalEl.textContent = info.institution || '-';

            const ownerEl = document.createElement('div');
            ownerEl.className = 'project-gate-cell';
            ownerEl.textContent = info.owner || '-';

            const slidesEl = document.createElement('div');
            slidesEl.className = 'project-gate-cell project-gate-number';
            slidesEl.textContent = project.slide_count || 0;

            const metricCells = metrics.map(({ key }) => {
                const cell = document.createElement('div');
                cell.className = 'project-gate-cell project-gate-number';
                cell.textContent = projectValue(project, key);
                return cell;
            });

            const foldersEl = document.createElement('div');
            foldersEl.className = 'project-gate-cell project-gate-number';
            foldersEl.textContent = project.folder_count || 0;

            const statusEl = document.createElement('div');
            statusEl.className = 'project-gate-cell';
            const statusChip = document.createElement('span');
            statusChip.className = 'project-gate-status';
            statusChip.textContent = info.status || 'active';
            statusEl.appendChild(statusChip);

            const actionEl = document.createElement('div');
            if (actions) {
                actions(actionEl, project, path);
            } else {
                actionEl.className = 'project-gate-action';
                actionEl.textContent = 'Open';
            }
            row.append(projectEl, hospitalEl, ownerEl, slidesEl, ...metricCells, foldersEl, statusEl, actionEl);
            row.addEventListener('click', () => enter(path));
            $projectGateList.appendChild(row);
        }
        renderPager(list.length, start + 1, start + paged.length, totalPages);
    }

    function show(projects = getProjects()) {
        if (!$projectGate) return;
        render(projects);
        $projectGate.hidden = false;
        document.body.classList.add('project-gate-open');
        onReady();
    }

    function hide() {
        if ($projectGate) $projectGate.hidden = true;
        document.documentElement.classList.remove('project-gate-boot');
        document.body.classList.remove('project-gate-open');
    }

    [$projectGateSearch, $projectGateHospital, $projectGateOwner, $projectGateStatus,
     $projectGatePageSize, $projectGateHasSlides, $projectGateHasFolders, $projectGateMinSlides]
        .filter(Boolean)
        .forEach((el) => {
            el.addEventListener(el.tagName === 'INPUT' ? 'input' : 'change', refresh);
        });

    if ($projectGateAdditional) {
        $projectGateAdditional.addEventListener('change', () => {
            if ($projectGateExtra) $projectGateExtra.hidden = !$projectGateAdditional.checked;
            refresh();
        });
    }

    return { show, hide };
}
