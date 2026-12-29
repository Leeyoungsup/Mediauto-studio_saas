// The aggregate and its constituent classes must never contribute twice.
const tumorClasses = ['Tumor', 'Invasive', 'In situ', 'Diffuse', 'Intestinal'];
export const colors = {
    'All tumor': '#e91e48', Tumor: '#ef3340', Invasive: '#ff8800', 'In situ': '#a33fff',
    Diffuse: '#ff8800', Intestinal: '#a33fff', Stroma: '#16bf68', Epithelium: '#1565ff',
    Immune: '#f9ce00', Muscle: '#00c6d8', Gastritis: '#e934ac', 'Intestinal metaplasia': '#00695c',
};

export function tissueChannels(channels) {
    return channels.filter(name => name !== 'All tumor' && name !== 'Background');
}

export function toggleMap(selected, name, checked) {
    const next = new Set(selected);
    if (checked) {
        if (name === 'All tumor') tumorClasses.forEach(item => next.delete(item));
        if (tumorClasses.includes(name)) next.delete('All tumor');
        next.add(name);
    } else {
        next.delete(name);
    }
    return next;
}

// PNG alpha is the model probability. Tint each alpha mask before adding the
// premultiplied colors, so overlapping tissue does not depend on selection order.
export function addProbabilityMap(output, scratch, image, color) {
    const { width, height } = output.canvas;
    scratch.globalCompositeOperation = 'copy';
    scratch.drawImage(image, 0, 0);
    scratch.globalCompositeOperation = 'source-in';
    scratch.fillStyle = color;
    scratch.fillRect(0, 0, width, height);
    output.globalCompositeOperation = 'lighter';
    output.drawImage(scratch.canvas, 0, 0);
}

function mountMaps(api, state, data, status, opacity) {
    const { viewer, slideId, controller: { signal } } = state;
    const list = document.getElementById('precise-channels');
    const clear = document.getElementById('precise-clear');
    const all = document.getElementById('precise-all');
    const tissues = tissueChannels(data.channels);
    const count = document.getElementById('precise-count');
    const hint = document.getElementById('precise-hint');
    const legend = document.getElementById('precise-legend');
    const percent = document.getElementById('precise-percent');
    const rows = new Map();
    const cache = new Map([[data.channel, Promise.resolve(data)]]);
    let selected = new Set();
    let rendered = new Set();
    let overlay = null;
    let revision = 0;

    async function read(name) {
        if (!cache.has(name)) cache.set(name, api.getPreciseHe(slideId, signal, name));
        try {
            const response = await cache.get(name);
            if (signal.aborted) return null;
            if (!response.heatmap_b64 || response.channel !== name || response.downsample !== data.downsample) {
                throw Error('Map unavailable');
            }
            const image = new Image();
            image.src = 'data:image/png;base64,' + response.heatmap_b64;
            await image.decode();
            return image;
        } catch (error) {
            cache.delete(name);
            throw error;
        }
    }

    function updateControls() {
        count.textContent = selected.size + ' selected';
        clear.disabled = !selected.size;
        all.disabled = tissues.every(name => selected.has(name));
        legend.hidden = selected.size !== 1;
        opacity.disabled = !selected.size;
        hint.textContent = selected.size > 1
            ? 'Colors blend by probability. All tumor replaces individual tumor classes.'
            : selected.size ? 'Check another map to compare classes by color.' : 'Original slide · Select a map to display it.';
        for (const [name, row] of rows) {
            row.input.checked = selected.has(name);
            row.dot.hidden = selected.size < 2;
            row.only.disabled = selected.size === 1 && selected.has(name);
        }
    }

    async function select(next) {
        const current = ++revision;
        selected = next;
        updateControls();
        status.textContent = 'Loading maps…';
        let image = null;
        let output, scratch;
        try {
            for (const name of next) {
                const source = await read(name);
                if (signal.aborted || revision !== current) return;
                if (next.size === 1) {
                    image = source;
                } else {
                    if (!output) {
                        const canvas = document.createElement('canvas');
                        canvas.width = source.naturalWidth;
                        canvas.height = source.naturalHeight;
                        output = canvas.getContext('2d');
                        scratch = canvas.cloneNode().getContext('2d');
                        image = canvas;
                    }
                    addProbabilityMap(output, scratch, source, colors[name]);
                }
            }
            rendered = next;
            overlay = image;
            status.textContent = next.size > 1 ? 'Class comparison' : [...next][0] || 'Original slide';
            viewer.requestRender();
        } catch {
            if (signal.aborted || revision !== current) return;
            selected = rendered;
            updateControls();
            status.textContent = 'Could not load selection. Try again.';
        }
    }

    for (const name of data.channels) {
        const row = document.createElement('div');
        row.className = 'precise-map';
        const label = document.createElement('label');
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.value = name;
        input.onchange = () => select(toggleMap(selected, name, input.checked));
        const dot = document.createElement('i');
        dot.style.backgroundColor = colors[name];
        label.append(input, dot, name);
        const only = document.createElement('button');
        only.type = 'button';
        only.textContent = 'Only';
        only.setAttribute('aria-label', 'Show only ' + name);
        only.onclick = () => select(new Set([name]));
        rows.set(name, { input, dot, only });
        row.append(label, only);
        list.append(row);
    }
    all.onclick = () => select(new Set(tissues));
    clear.onclick = () => select(new Set());
    opacity.oninput = () => {
        percent.value = opacity.value + '%';
        viewer.requestRender();
    };
    state.layer = {
        draw(ctx, target) {
            if (!overlay || target.slideId !== slideId || signal.aborted) return;
            const [left, top] = target.sceneToCanvas(0, 0);
            ctx.save();
            ctx.globalAlpha = Number(opacity.value) / 100;
            ctx.imageSmoothingEnabled = true;
            const scale = data.downsample * target.zoom;
            ctx.drawImage(overlay, left, top, overlay.width * scale, overlay.height * scale);
            ctx.restore();
        },
    };
    viewer.addOverlayLayer(state.layer);
    select(new Set(data.organ === 'Stomach' ? tissues : [data.channel]));
}

// Only the active H&E slide owns the panel. Drop late reads when changing slides or topics.
let active;

export function syncPrecisePanel(api, viewer, slideId, canRun) {
    if (active && active.viewer === viewer && active.slideId === slideId && active.canRun === canRun) return;
    if (active) {
        active.controller.abort();
        active.viewer.preciseActive = false;
        active.viewer.canEditDetectionResults = active.canRun;
        active.viewer.removeOverlayLayer(active.layer);
        active.viewer.requestRender();
        active = null;
    }
    const status = document.getElementById('precise-status');
    const start = document.getElementById('precise-start');
    const result = document.getElementById('precise-result');
    const opacity = document.getElementById('precise-opacity');
    const empty = document.getElementById('precise-empty');
    empty.hidden = false;
    document.getElementById('precise-channels').replaceChildren();
    document.getElementById('precise-clear').onclick = null;
    document.getElementById('precise-all').onclick = null;
    result.hidden = start.hidden = true;
    start.onclick = opacity.oninput = null;
    empty.textContent = 'Open an H&E slide to review heatmaps.';
    status.textContent = '';
    if (!slideId) return;

    const controller = new AbortController();
    const { signal } = controller;
    viewer.preciseActive = true;
    viewer.canEditDetectionResults = false;
    viewer.requestRender();
    const state = { viewer, slideId, controller, canRun };
    active = state;
    async function load(run = false) {
        start.hidden = true;
        empty.textContent = 'Loading heatmaps…';
        try {
            if (run) {
                const { task_id } = await api.startPreciseHe(slideId);
                while (!signal.aborted) {
                    const task = await api.getTaskStatus(task_id, { signal });
                    if (signal.aborted) return;
                    if (task.status === 'completed') break;
                    if (['error', 'cancelled'].includes(task.status)) throw Error('Segmentation stopped');
                    status.textContent = task.status === 'queued' ? 'Queued…' : 'Segmenting · ' + task.progress + '%';
                    await new Promise(resolve => setTimeout(resolve, 1500));
                }
            }
            if (signal.aborted) return;
            const data = await api.getPreciseHe(slideId, signal);
            if (signal.aborted) return;
            if (!data.heatmap_b64) {
                empty.textContent = 'No saved segmentation for this slide.';
                status.textContent = '';
                start.hidden = !canRun;
                return;
            }
            mountMaps(api, state, data, status, opacity);
            empty.hidden = true;
            result.hidden = false;
        } catch {
            if (signal.aborted) return;
            empty.textContent = 'Could not load segmentation.';
            status.textContent = '';
            start.hidden = !canRun;
        }
    }
    if (canRun) start.onclick = () => load(true);
    load();
}
