// Only the two H&E collections have a matching segmentation model.
export const preciseTasks = [
    { root: 'HnE(BR)', model: 'Precise HE Heatmap', variant: 'Breast', label: 'Precise Breast HE' },
    { root: 'HnE(ST)', model: 'Precise HE Heatmap', variant: 'Stomach', label: 'Precise Stomach HE' },
];

export function matchesCollection(option, path) {
    return !option.root || option.root === String(path || '').split(/[\\/]/).find(Boolean);
}
