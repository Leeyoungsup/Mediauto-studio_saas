import { buildCatalog, isAiProject, isAnnotationPath } from './product-data.js?v=20261229-pdl1-group';

export function uploadGroups(projects, workspace) {
    if (workspace === 'annotation') {
        return [
            { title: 'Annotation projects', projects: projects.filter(p => !isAiProject(p)) },
            { title: 'Shared AI projects', projects: projects.filter(isAiProject) },
        ].filter(group => group.projects.length);
    }
    // Virtual Stain uses the same folders as the marker projects.
    return buildCatalog(projects).filter(card => !card.shared).map(card => ({
        title: card.title,
        projects: card.datasets.map(dataset => dataset.project),
    }));
}

export function initialWorkspace(params) {
    return params.get('workspace') === 'annotation' || isAnnotationPath(params.get('path'))
        ? 'annotation' : 'ai';
}

export function setupUploadTargets(authFetch, onChange) {
    const params = new URLSearchParams(location.search);
    const tabs = document.getElementById('upload-workspace');
    const project = document.getElementById('project-select');
    const folder = document.getElementById('folder-select');
    const note = document.getElementById('upload-target-note');
    const blocked = document.getElementById('upload-blocked');
    let workspace = initialWorkspace(params);
    const paths = new Map([[workspace, params.get('path') || '']]);
    let projects = [];
    let folders = [];

    function status(message = '') {
        blocked.hidden = !message;
        blocked.textContent = message;
        note.textContent = folder.value
            ? [project.selectedOptions[0].textContent, ...folder.value.split('/').slice(1)].join(' / ')
            : '';
        onChange(Boolean(folder.value));
    }

    function renderFolders(path) {
        folder.replaceChildren();
        folder.disabled = !project.value;
        if (!project.value) {
            status(project.options.length > 1 ? 'Choose a project to add slides.' : 'No projects available in this workspace.');
            return;
        }
        folder.add(new Option('Project root', project.value));
        for (const name of folders) {
            if (name.startsWith(project.value + '/')) {
                folder.add(new Option(name.slice(project.value.length + 1), name));
            }
        }
        folder.value = path;
        if (!folder.value) {
            folder.prepend(new Option('Select a folder', ''));
            folder.value = '';
            status('The previous folder is unavailable. Choose a destination.');
            return;
        }
        status();
    }

    function render() {
        const path = paths.get(workspace) || '';
        project.replaceChildren(new Option('Select a project', ''));
        for (const group of uploadGroups(projects, workspace)) {
            const options = document.createElement('optgroup');
            options.label = group.title;
            for (const item of group.projects) {
                const root = item.path || item.name;
                options.append(new Option(item.info?.title || root, root));
            }
            project.append(options);
        }
        project.disabled = project.options.length === 1;
        project.value = path.split('/')[0];
        if (!project.value) project.value = '';
        renderFolders(path);
    }

    tabs.querySelector(`input[value="${workspace}"]`).checked = true;
    tabs.addEventListener('change', event => {
        paths.set(workspace, folder.value);
        workspace = event.target.value;
        render();
    });
    project.addEventListener('change', () => renderFolders(project.value));
    folder.addEventListener('change', () => status(folder.value ? '' : 'Choose a destination folder.'));

    async function load() {
        tabs.disabled = project.disabled = folder.disabled = true;
        status('Loading projects…');
        try {
            const [projectRes, folderRes] = await Promise.all([
                authFetch('/slides/projects'), authFetch('/slides/folder-tree'),
            ]);
            if (!projectRes.ok || !folderRes.ok) throw new Error('Unable to load upload destinations');
            projects = (await projectRes.json()).projects || [];
            folders = (await folderRes.json()).folders || [];
            tabs.disabled = false;
            render();
        } catch {
            status('Could not load upload destinations. Reopen the upload window to try again.');
        }
    }
    load();
}
