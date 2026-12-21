import { usesFlat5Classes } from './pd-score.js?v=20261217-confidence-preferences';

function refreshConfidenceFilter(viewer) {
    viewer._heatmapImage = null;
    viewer._buildHeatmapCache();
    viewer.requestRender();
}

function isThreshold(value) {
    return Number.isFinite(value) && value >= 0 && value <= 1;
}

function preferenceKey(model, variant, result) {
    const schema = model === 'Quanti PD-L1' && usesFlat5Classes(result) ? 'flat5' : '';
    return JSON.stringify(['detection_confidence', model, variant || '', schema]);
}

function buildSlider(label, accessibleLabel) {
    const row = document.createElement('label');
    row.className = 'class-conf-slider';
    const input = document.createElement('input');
    input.type = 'range';
    input.min = '0';
    input.max = '1';
    input.step = '0.01';
    input.setAttribute('aria-label', accessibleLabel);
    const value = document.createElement('span');
    value.className = 'conf-label';
    row.append(label, input, value);
    return { row, input, value };
}

export function createDetectionConfidencePreferences(savePreferences, onSaveError) {
    let preferences = {};
    const saves = new Map();

    return {
        load(savedPreferences) {
            preferences = { ...savedPreferences };
        },

        apply(viewer, model, variant, result) {
            const preference = preferences[preferenceKey(model, variant, result)];
            let changed = false;
            for (const id of Object.keys(viewer.classConfidence)) {
                const value = [preference?.classes?.[id], preference?.all, result.class_confidence?.[id]].find(isThreshold);
                if (value === undefined || value === viewer.classConfidence[id]) continue;
                viewer.classConfidence[id] = value;
                changed = true;
            }
            if (changed) refreshConfidenceFilter(viewer);
        },

        sliders(viewer, model, variant, result, onFilterChanged) {
            const key = preferenceKey(model, variant, result);
            const thresholds = viewer.classConfidence;
            const byClass = new Map();
            const all = buildSlider('All Confidence', 'All classes confidence threshold');
            all.row.classList.add('class-conf-slider-all');
            let timer;

            const getPreference = () => preferences[key] || {};
            const syncAll = () => {
                const values = new Set(Object.values(thresholds));
                const uniform = values.size === 1;
                const baseline = getPreference().all;
                all.input.value = uniform ? values.values().next().value
                    : isThreshold(baseline) ? baseline : viewer.defaultConfidence ?? 0.01;
                all.value.textContent = uniform ? all.input.valueAsNumber.toFixed(2) : 'Mixed';
                all.input.setAttribute('aria-valuetext', uniform ? all.value.textContent : 'Mixed thresholds');
            };
            const refresh = () => {
                clearTimeout(timer);
                timer = setTimeout(() => {
                    if (viewer.classConfidence !== thresholds) return;
                    refreshConfidenceFilter(viewer);
                    onFilterChanged();
                }, 120);
            };
            const persist = () => {
                const preference = preferences[key];
                if (!preference) return;
                const save = (saves.get(key) || Promise.resolve())
                    .then(() => savePreferences({ [key]: preference }))
                    .catch(onSaveError);
                saves.set(key, save);
                save.finally(() => {
                    if (saves.get(key) === save) saves.delete(key);
                });
            };

            syncAll();
            all.input.addEventListener('input', () => {
                const threshold = all.input.valueAsNumber;
                preferences[key] = { all: threshold, classes: {} };
                for (const id of Object.keys(thresholds)) thresholds[id] = threshold;
                for (const { input, value } of byClass.values()) {
                    input.value = threshold;
                    value.textContent = threshold.toFixed(2);
                }
                syncAll();
                refresh();
            });
            all.input.addEventListener('change', persist);

            return {
                all: all.row,
                forClass(id, name) {
                    const control = buildSlider('Confidence', `${name} confidence threshold`);
                    const { input, value } = control;
                    byClass.set(id, control);
                    input.value = thresholds[id] ?? viewer.defaultConfidence ?? 0.01;
                    value.textContent = input.valueAsNumber.toFixed(2);
                    input.addEventListener('input', () => {
                        const threshold = input.valueAsNumber;
                        const preference = getPreference();
                        preferences[key] = { ...preference, classes: { ...preference.classes, [id]: threshold } };
                        thresholds[id] = threshold;
                        value.textContent = threshold.toFixed(2);
                        syncAll();
                        refresh();
                    });
                    input.addEventListener('change', persist);
                    return control.row;
                },
            };
        },
    };
}
