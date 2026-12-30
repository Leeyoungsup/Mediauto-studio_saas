import { preciseTasks, matchesCollection } from './precise-tasks.js?v=20261230-precise';
import { esc as _esc } from './common-utils.js?v=20261204-folder-icon';
const $projectAiEnabledInput = document.getElementById('project-ai-enabled-input');
const $projectAiTaskList = document.getElementById('project-ai-task-list');
const $annotationAiSelect = document.getElementById('annotation-ai-select');
const $annotationAiEnabledInput = document.getElementById('annotation-ai-enabled-input');

const PROJECT_AI_TASK_OPTIONS = [
    { model: 'Quanti HE', variant: 'Stomach', label: 'Quanti HE - Stomach' },
    { model: 'Quanti HE', variant: 'Breast', label: 'Quanti HE - Breast' },
    { model: 'Quanti HE', variant: 'Other', label: 'Quanti HE - Other' },
    ...preciseTasks,
    ...['Stomach', 'Breast'].flatMap(tissue => ['A', 'B', 'C'].map(test => ({
        model: 'Quanti PD-L1', variant: `${tissue}_Test_${test}`,
        group: `Quanti PD-L1 - ${tissue} (CPS)`, label: `Test ${test}`,
    }))),
    { model: 'Quanti PD-L1', variant: 'Lung', label: 'Quanti PD-L1 - Lung (TPS)' },
    { model: 'Quanti IHC', variant: 'HER2', label: 'Quanti IHC - HER2' },
    { model: 'Quanti IHC', variant: 'ER_PR', label: 'Quanti IHC - ER/PR (Allred)' },
    { model: 'Quanti IHC', variant: 'KI_67', label: 'Quanti IHC - KI-67' },
    { model: 'VS IHC', variant: 'ihc_membrane', label: 'VS IHC (Virtual Stain)', mpp: true },
];
const PROJECT_VS_MPP_CHOICES = [
    { value: 4.0, label: '4.0 um/px (x2.5)' },
    { value: 2.0, label: '2.0 um/px (x5)' },
    { value: 1.0, label: '1.0 um/px (x10)' },
    { value: 0.5, label: '0.5 um/px (x20)' },
];
const ANNOTATION_AI_OPTIONS = [
    { key: 'quanti_he_breast', label: 'Quanti HE-breast', group: 'Inherited AI' },
    { key: 'quanti_he_stomach', label: 'Quanti HE-stomach', group: 'Inherited AI' },
    { key: 'quanti_he_other', label: 'Quanti HE-other', group: 'Inherited AI' },
    { key: 'quanti_pd_l1_stomach', label: 'Quanti PD-L1 - Stomach (CPS)', group: 'Inherited AI' },
    { key: 'quanti_pd_l1_stomach_test_a', label: 'Quanti PD-L1 - Stomach (CPS)_Test A', group: 'Inherited AI' },
    { key: 'quanti_pd_l1_stomach_test_b', label: 'Quanti PD-L1 - Stomach (CPS)_Test B', group: 'Inherited AI' },
    { key: 'quanti_pd_l1_stomach_test_c', label: 'Quanti PD-L1 - Stomach (CPS)_Test C', group: 'Inherited AI' },
    { key: 'quanti_pd_l1_breast_test_a', label: 'Quanti PD-L1 - Breast (CPS)_Test A', group: 'Inherited AI' },
    { key: 'quanti_pd_l1_breast_test_b', label: 'Quanti PD-L1 - Breast (CPS)_Test B', group: 'Inherited AI' },
    { key: 'quanti_pd_l1_breast_test_c', label: 'Quanti PD-L1 - Breast (CPS)_Test C', group: 'Inherited AI' },
    { key: 'quanti_pd_l1_lung', label: 'Quanti PD-L1 - Lung (TPS)', group: 'Inherited AI' },
    { key: 'quanti_ihc_her2', label: 'Quanti IHC - HER2', group: 'Inherited AI' },
    { key: 'quanti_ihc_er_pr', label: 'Quanti IHC - ER/PR (Allred)', group: 'Inherited AI' },
    { key: 'quanti_ihc_ki_67', label: 'Quanti IHC - KI-67', group: 'Inherited AI' },
    { key: 'hne', label: 'HnE', group: 'Non-inherited AI' },
    { key: 'ihc_membrane', label: 'IHC Membrane', group: 'Non-inherited AI' },
    { key: 'ihc_nucleus', label: 'IHC Nucleus', group: 'Non-inherited AI' },
    { key: 'ihc_membrane_breast', label: 'IHC Membrane (Breast)', group: 'Non-inherited AI' },
    { key: 'ihc_nucleus_breast', label: 'IHC Nucleus (Breast)', group: 'Non-inherited AI' },
];

function setProjectAiListEnabled(enabled) {
    if (!$projectAiTaskList) return;
    $projectAiTaskList.classList.toggle('disabled', !enabled);
    $projectAiTaskList.querySelectorAll('input').forEach(input => {
        input.disabled = !enabled;
    });
}

function renderAnnotationAiOptions(selectedKey = '') {
    if (!$annotationAiSelect) return;
    const current = selectedKey || $annotationAiSelect.value || '';
    const groups = [];
    for (const opt of ANNOTATION_AI_OPTIONS) {
        let group = groups.find(item => item.label === opt.group);
        if (!group) {
            group = { label: opt.group, items: [] };
            groups.push(group);
        }
        group.items.push(opt);
    }
    $annotationAiSelect.innerHTML = '<option value="">Select annotation AI</option>' + groups.map(group => `
        <optgroup label="${_esc(group.label)}">
            ${group.items.map(opt => `<option value="${_esc(opt.key)}"${opt.key === current ? ' selected' : ''}>${_esc(opt.label)}</option>`).join('')}
        </optgroup>
    `).join('');
}

function setAnnotationAiEnabled(enabled) {
    if ($annotationAiSelect) $annotationAiSelect.disabled = !enabled;
}

function renderProjectAiTasks(tasks = [], projectPath) {
    if (!$projectAiTaskList) return;
    const selected = new Set();
    const vsMpps = {};
    for (const task of tasks || []) {
        if (task?.model === 'VS IHC') {
            if (!vsMpps[task.variant]) vsMpps[task.variant] = new Set();
            vsMpps[task.variant].add(Number(task.target_mpp ?? 2.0));
        } else if (task?.model && task?.variant) {
            selected.add(`${task.model}::${task.variant}`);
        }
    }
    $projectAiTaskList.innerHTML = '';
    const groups = new Map();
    for (const opt of PROJECT_AI_TASK_OPTIONS) {
        if (!matchesCollection(opt, projectPath)) continue;
        const wrap = document.createElement('div');
        wrap.className = 'project-ai-item';
        wrap.dataset.model = opt.model;
        wrap.dataset.variant = opt.variant;
        if (opt.mpp) {
            const current = vsMpps[opt.variant] || new Set();
            const isChecked = current.size > 0;
            wrap.innerHTML = `
                <label class="project-ai-row">
                    <input type="checkbox" class="project-ai-parent"${isChecked ? ' checked' : ''}>
                    <span>${_esc(opt.label)}</span>
                </label>
                <div class="project-ai-sub"${isChecked ? '' : ' hidden'}>
                    ${PROJECT_VS_MPP_CHOICES.map(m => `
                        <label class="project-ai-sub-row">
                            <input type="checkbox" class="project-ai-mpp" data-mpp="${m.value}"${current.has(m.value) ? ' checked' : ''}>
                            <span>${_esc(m.label)}</span>
                        </label>
                    `).join('')}
                </div>
            `;
            const parent = wrap.querySelector('.project-ai-parent');
            const sub = wrap.querySelector('.project-ai-sub');
            parent?.addEventListener('change', () => {
                if (parent.checked) {
                    sub.hidden = false;
                    if (!wrap.querySelector('.project-ai-mpp:checked')) {
                        const def = wrap.querySelector('.project-ai-mpp[data-mpp="2"]');
                        if (def) def.checked = true;
                    }
                } else {
                    sub.hidden = true;
                    wrap.querySelectorAll('.project-ai-mpp').forEach(cb => { cb.checked = false; });
                }
            });
        } else {
            const key = `${opt.model}::${opt.variant}`;
            wrap.innerHTML = `
                <label class="project-ai-row">
                    <input type="checkbox" class="project-ai-task" ${selected.has(key) ? ' checked' : ''}>
                    <span>${_esc(opt.label)}</span>
                </label>
            `;
        }
        if (!opt.group) {
            $projectAiTaskList.appendChild(wrap);
            continue;
        }
        if (!groups.has(opt.group)) {
            const group = document.createElement('fieldset');
            group.className = 'project-ai-task-group';
            const legend = document.createElement('legend');
            legend.textContent = opt.group;
            group.appendChild(legend);
            groups.set(opt.group, group);
            $projectAiTaskList.appendChild(group);
        }
        groups.get(opt.group).appendChild(wrap);
    }
    setProjectAiListEnabled(Boolean($projectAiEnabledInput?.checked));
}

function collectProjectAiTasks() {
    if (!$projectAiTaskList) return [];
    const tasks = [];
    $projectAiTaskList.querySelectorAll('.project-ai-item').forEach(wrap => {
        const model = wrap.dataset.model;
        const variant = wrap.dataset.variant;
        if (model === 'VS IHC') {
            const parent = wrap.querySelector('.project-ai-parent');
            if (!parent?.checked) return;
            wrap.querySelectorAll('.project-ai-mpp:checked').forEach(cb => {
                tasks.push({ model, variant, target_mpp: parseFloat(cb.dataset.mpp) });
            });
        } else if (wrap.querySelector('.project-ai-task')?.checked) {
            tasks.push({ model, variant });
        }
    });
    return tasks;
}

export function summarizeProjectAi(info) {
    if (!info?.project_ai_enabled) return '-';
    const tasks = (Array.isArray(info.project_ai_tasks) ? info.project_ai_tasks : [])
        .filter(task => !(['Quanti PD-L1', 'PD-Score'].includes(task?.model) && task?.variant === 'Stomach'));
    if (!tasks.length) return '<span class="project-ai-badge muted">Enabled, empty</span>';
    const labels = tasks.map(task => {
        const opt = PROJECT_AI_TASK_OPTIONS.find(item => item.model === task?.model && item.variant === task?.variant);
        const modelClass = projectAiModelClass(task?.model);
        if (task?.model === 'VS IHC' && task.target_mpp != null) {
            const mpp = PROJECT_VS_MPP_CHOICES.find(item => Number(item.value) === Number(task.target_mpp));
            return {
                label: `${opt?.label || 'VS IHC'}${mpp ? ` ${mpp.label}` : ''}`,
                cls: modelClass,
            };
        }
        return {
            label: opt ? [opt.group, opt.label].filter(Boolean).join(' · ') : [task?.model, task?.variant].filter(Boolean).join(' - '),
            cls: modelClass,
        };
    }).filter(item => item.label);
    return `<div class="project-ai-list">${labels.map(item => `<span class="project-ai-chip ${item.cls}">${_esc(item.label)}</span>`).join('')}</div>`;
}

function projectAiModelClass(model) {
    if (model === 'Quanti HE') return 'model-he';
    if (model === 'Quanti PD-L1') return 'model-pdl1';
    if (model === 'Quanti IHC') return 'model-ihc';
    if (model === 'VS IHC') return 'model-vs';
    return 'model-default';
}

$projectAiEnabledInput?.addEventListener('change', () => {
    setProjectAiListEnabled($projectAiEnabledInput.checked);
});
$annotationAiEnabledInput?.addEventListener('change', () => {
    setAnnotationAiEnabled($annotationAiEnabledInput.checked);
});

export function fillProjectAi(info, projectPath) {
    if ($projectAiEnabledInput) {
        $projectAiEnabledInput.checked = Boolean(info.project_ai_enabled);
    }
    renderProjectAiTasks(info.project_ai_tasks || [], projectPath);
    if ($annotationAiEnabledInput) {
        $annotationAiEnabledInput.checked = Boolean(info.annotation_ai_enabled);
    }
    renderAnnotationAiOptions(info.annotation_ai?.key || '');
    setAnnotationAiEnabled(Boolean(info.annotation_ai_enabled));
}

export function projectAiFields() {
    return {
        project_ai_enabled: Boolean($projectAiEnabledInput?.checked),
        project_ai_tasks_json: JSON.stringify(collectProjectAiTasks()),
        annotation_ai_enabled: Boolean($annotationAiEnabledInput?.checked),
        annotation_ai_key: $annotationAiSelect?.value || '',
    };
}
