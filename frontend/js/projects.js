import { esc as _esc } from './common-utils.js?v=20261204-folder-icon';
import { startProjectPage, authFetch, fetchProjects } from './project-session.js?v=20261229-pdl1-group';
import { projectAiFields, fillProjectAi, summarizeProjectAi } from './project-ai.js?v=20261230-precise';

import { createCatalog } from './product-catalog.js?v=20261229-all';

const updateCatalog = createCatalog();
const currentUser = startProjectPage('project');
const $projectTableBody = document.getElementById('project-table-body');
const $projectPager = document.getElementById('project-pager');
const $projectPagePrev = document.getElementById('project-page-prev');
const $projectPageNext = document.getElementById('project-page-next');
const $projectPageInfo = document.getElementById('project-page-info');
const $btnNewProject = document.getElementById('btn-new-project');
const $btnRefreshProjects = document.getElementById('btn-refresh-projects');
const $projectDialog = document.getElementById('project-dialog');
const $projectDialogTitle = document.getElementById('project-dialog-title');
const $projectDialogClose = document.getElementById('project-dialog-close');
const $projectDialogCancel = document.getElementById('project-dialog-cancel');
const $projectTitleInput = document.getElementById('project-title-input');
const $projectInstitutionInput = document.getElementById('project-institution-input');
const $projectDepartmentInput = document.getElementById('project-department-input');
const $projectOwnerInput = document.getElementById('project-owner-input');
const $projectStatusInput = document.getElementById('project-status-input');
const $projectDueInput = document.getElementById('project-due-input');
const $projectDescriptionInput = document.getElementById('project-description-input');

const $projectMoveDialog = document.getElementById('project-move-dialog');
const $projectMoveClose = document.getElementById('project-move-close');
const $projectMoveCancel = document.getElementById('project-move-cancel');
const $moveFolderSelect = document.getElementById('move-folder-select');
const $moveProjectSelect = document.getElementById('move-project-select');
const $projectOpenDialog = document.getElementById('project-open-dialog');
const $projectOpenClose = document.getElementById('project-open-close');
const $projectOpenTitle = document.getElementById('project-open-title');
const $projectOpenAi = document.getElementById('project-open-ai');
const $projectOpenOptions = document.querySelectorAll('[data-open-page]');

let _projects = [];
let _projectPage = 1;
const PROJECT_PAGE_SIZE = 10;
let _projectDialogMode = 'create';
let _editingProjectPath = '';
let _openingProjectPath = '';

function canEditProjects() {
    return currentUser && currentUser.str_role !== 'viewer' && currentUser.str_role !== 'labeler';
}

function canDeleteProjects() {
    return currentUser && currentUser.str_role === 'admin';
}

function projectInfoPayload() {
    return {
        title: $projectTitleInput.value.trim(),
        institution: $projectInstitutionInput.value.trim(),
        department: $projectDepartmentInput.value.trim(),
        owner: $projectOwnerInput.value.trim(),
        status: $projectStatusInput.value,
        due_date: $projectDueInput.value,
        description: $projectDescriptionInput.value.trim(),
        ...projectAiFields(),
    };
}

function makeInternalProjectName(title) {
    const base = (title || '')
        .trim()
        .toLowerCase()
        .replace(/[^a-z0-9_-]+/g, '_')
        .replace(/^_+|_+$/g, '')
        .slice(0, 40) || 'project';
    return `${base}_${Date.now().toString(36)}`;
}

async function postForm(path, fields) {
    const form = new FormData();
    for (const [key, value] of Object.entries(fields)) {
        form.append(key, value == null ? '' : String(value));
    }
    const res = await authFetch(path, { method: 'POST', body: form });
    if (!res || !res.ok) throw new Error(res ? await res.text() : 'Request failed');
    return res.json();
}

function openProjectDialog(mode, project = null) {
    if (!$projectDialog) return;
    _projectDialogMode = mode;
    _editingProjectPath = project ? project.path : '';
    const info = project?.info || {};
    $projectDialogTitle.textContent = mode === 'create' ? 'New Project' : 'Project Information';
    $projectTitleInput.value = info.title || project?.name || '';
    $projectInstitutionInput.value = info.institution || '';
    $projectDepartmentInput.value = info.department || '';
    $projectOwnerInput.value = info.owner || '';
    $projectStatusInput.value = info.status || 'active';
    $projectDueInput.value = info.due_date || '';
    $projectDescriptionInput.value = info.description || '';
    fillProjectAi(info, _editingProjectPath);
    $projectDialog.showModal();
}

function closeProjectDialog() {
    if ($projectDialog?.open) $projectDialog.close();
}

function closeProjectOpenDialog() {
    if ($projectOpenDialog?.open) $projectOpenDialog.close();
}

function openProjectRouteDialog(project) {
    const projectPath = project?.path || project?.name || '';
    if (!projectPath) return;
    const info = project.info || {};
    _openingProjectPath = projectPath;
    if ($projectOpenTitle) {
        $projectOpenTitle.textContent = info.title || project.name || projectPath;
    }
    if ($projectOpenDialog?.showModal) $projectOpenDialog.showModal();
    else location.href = `/ai?path=${encodeURIComponent(projectPath)}`;
}

function openSelectedProjectRoute(page) {
    if (!_openingProjectPath) return;
    closeProjectOpenDialog();
    location.href = `/${page}?path=${encodeURIComponent(_openingProjectPath)}`;
}

async function saveProjectDialog() {
    const payload = projectInfoPayload();
    if (!payload.title) throw new Error('Project title is required.');
    if (_projectDialogMode === 'create') {
        await postForm('/slides/project/create', {
            name: makeInternalProjectName(payload.title),
            ...payload,
        });
    } else {
        await postForm('/slides/project/update', {
            name: _editingProjectPath,
            ...payload,
        });
    }
    closeProjectDialog();
    await loadProjects();
}

async function deleteProject(project) {
    if (!confirm(`Delete empty project "${project.name}"?`)) return;
    await postForm('/slides/project/delete', { name: project.name });
    await loadProjects();
}

async function openMoveFolderDialog(project) {
    if (!$projectMoveDialog) return;
    const res = await authFetch('/slides/folder-tree');
    if (!res || !res.ok) throw new Error('Failed to load folders');
    const data = await res.json();
    const folders = (data.folders || []).filter(f => f.includes('/'));
    $moveFolderSelect.innerHTML = '';
    $moveProjectSelect.innerHTML = '';
    for (const folder of folders) {
        const opt = document.createElement('option');
        opt.value = folder;
        opt.textContent = '/' + folder;
        if (folder.startsWith(project.path + '/')) opt.selected = true;
        $moveFolderSelect.appendChild(opt);
    }
    for (const p of _projects) {
        const opt = document.createElement('option');
        opt.value = p.path;
        opt.textContent = p.name;
        if (p.path !== project.path) $moveProjectSelect.appendChild(opt);
    }
    if (!$moveFolderSelect.options.length || !$moveProjectSelect.options.length) {
        alert('Movable folders or target projects are not available.');
        return;
    }
    $projectMoveDialog.showModal();
}

async function saveMoveFolderDialog() {
    await postForm('/slides/project/move-folder', {
        src_path: $moveFolderSelect.value,
        dst_project: $moveProjectSelect.value,
    });
    if ($projectMoveDialog?.open) $projectMoveDialog.close();
    await loadProjects();
}

async function moveSlidesToTop(project, button) {
    const projectName = project.info?.title || project.name;
    if (!confirm(`Move slides from all subfolders of "${projectName}" to the project top level? Slides with duplicate names will stay in their folders.`)) return;
    button.disabled = true;
    button.textContent = 'Moving…';
    try {
        const { moved, skipped } = await postForm('/slides/project/move-slides-to-top', {
            name: project.path || project.name,
        });
        const summary = [`Moved ${moved.length} slide(s).`];
        if (skipped.length) {
            summary.push(`Skipped ${skipped.length} slide(s).`);
            summary.push(...skipped.slice(0, 10).map(item => `${item.path} · ${item.reason}`));
            if (skipped.length > 10) summary.push(`And ${skipped.length - 10} more.`);
        }
        await loadProjects();
        alert(summary.join('\n'));
    } catch (err) {
        alert(err.message);
    } finally {
        button.disabled = false;
        button.textContent = 'Move Slides to Top Level';
    }
}

function renderProjects(projects) {
    if (!$projectTableBody) return;
    $projectTableBody.innerHTML = '';
    if (!projects.length) {
        $projectTableBody.innerHTML = '<tr><td colspan="7" class="project-empty">No projects yet</td></tr>';
        if ($projectPager) $projectPager.hidden = true;
        return;
    }
    const totalPages = Math.max(1, Math.ceil(projects.length / PROJECT_PAGE_SIZE));
    _projectPage = Math.min(Math.max(_projectPage, 1), totalPages);
    const start = (_projectPage - 1) * PROJECT_PAGE_SIZE;
    const pagedProjects = projects.slice(start, start + PROJECT_PAGE_SIZE);
    if ($projectPager) $projectPager.hidden = projects.length <= PROJECT_PAGE_SIZE;
    if ($projectPageInfo) $projectPageInfo.textContent = `${_projectPage} / ${totalPages}`;
    if ($projectPagePrev) $projectPagePrev.disabled = _projectPage <= 1;
    if ($projectPageNext) $projectPageNext.disabled = _projectPage >= totalPages;
    for (const project of pagedProjects) {
        const info = project.info || {};
        const projectPath = project.path || project.name;
        const tr = document.createElement('tr');
        const subtitle = info.description
            ? `<span class="project-subtitle">${_esc(info.description)}</span>`
            : '';
        tr.innerHTML = `
            <td><div class="project-title">
                <a href="/ai?path=${encodeURIComponent(projectPath)}" class="project-open-link">${_esc(info.title || project.name)}</a>
                ${subtitle}
            </div></td>
            <td>${_esc(info.institution || '-')}</td>
            <td>${_esc(info.owner || '-')}</td>
            <td><span class="project-status">${_esc(info.status || 'active')}</span></td>
            <td>${project.slide_count || 0}</td>
            <td>${summarizeProjectAi(info)}</td>
            <td><div class="project-actions-cell"></div></td>
        `;
        tr.querySelector('.project-open-link')?.addEventListener('click', (e) => {
            e.preventDefault();
            openProjectRouteDialog(project);
        });
        const actions = tr.querySelector('.project-actions-cell');
        const openBtn = document.createElement('button');
        openBtn.className = 'project-mini-btn';
        openBtn.textContent = 'Open';
        openBtn.addEventListener('click', () => openProjectRouteDialog(project));
        actions.appendChild(openBtn);
        if (canEditProjects()) {
            const editBtn = document.createElement('button');
            editBtn.className = 'project-mini-btn';
            editBtn.textContent = 'Info';
            editBtn.addEventListener('click', () => openProjectDialog('edit', project));
            actions.appendChild(editBtn);
            if (project.folder_count > 0) {
                const moveBtn = document.createElement('button');
                moveBtn.type = 'button';
                moveBtn.className = 'project-mini-btn';
                moveBtn.textContent = 'Move Slides to Top Level';
                moveBtn.addEventListener('click', () => moveSlidesToTop(project, moveBtn));
                actions.appendChild(moveBtn);
            }
        }
        if (canDeleteProjects()) {
            const deleteBtn = document.createElement('button');
            deleteBtn.className = 'project-mini-btn danger';
            deleteBtn.textContent = 'Delete';
            deleteBtn.addEventListener('click', () => deleteProject(project).catch(err => alert(err.message)));
            actions.appendChild(deleteBtn);
        }
        $projectTableBody.appendChild(tr);
    }
}

async function loadProjects() {
    try {
        _projects = await fetchProjects();
        updateCatalog(_projects);
        renderProjects(_projects);
    } catch {
        document.getElementById('product-grid').textContent = 'Failed to load products';
        $projectTableBody.innerHTML = '<tr><td colspan="7" class="project-empty">Failed to load projects</td></tr>';
    }
}

window.addEventListener('message', (event) => {
    if (event.data?.type === 'upload-complete') loadProjects();
});

if (!canEditProjects()) $btnNewProject.hidden = true;
$btnRefreshProjects?.addEventListener('click', () => loadProjects());
$projectPagePrev?.addEventListener('click', () => {
    if (_projectPage <= 1) return;
    _projectPage -= 1;
    renderProjects(_projects);
});
$projectPageNext?.addEventListener('click', () => {
    const totalPages = Math.max(1, Math.ceil(_projects.length / PROJECT_PAGE_SIZE));
    if (_projectPage >= totalPages) return;
    _projectPage += 1;
    renderProjects(_projects);
});
$btnNewProject?.addEventListener('click', () => openProjectDialog('create'));
$projectDialogClose?.addEventListener('click', closeProjectDialog);
$projectDialogCancel?.addEventListener('click', closeProjectDialog);
$projectDialog?.addEventListener('submit', (e) => {
    e.preventDefault();
    saveProjectDialog().catch(err => alert(err.message));
});
$projectMoveClose?.addEventListener('click', () => { if ($projectMoveDialog?.open) $projectMoveDialog.close(); });
$projectMoveCancel?.addEventListener('click', () => { if ($projectMoveDialog?.open) $projectMoveDialog.close(); });
$projectMoveDialog?.addEventListener('submit', (e) => {
    e.preventDefault();
    saveMoveFolderDialog().catch(err => alert(err.message));
});
$projectOpenClose?.addEventListener('click', closeProjectOpenDialog);
$projectOpenAi?.addEventListener('click', () => openSelectedProjectRoute('ai'));
$projectOpenOptions.forEach(button => {
    button.addEventListener('click', () => openSelectedProjectRoute(button.dataset.openPage));
});

if (currentUser) loadProjects();
