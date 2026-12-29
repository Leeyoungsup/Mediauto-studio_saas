// Project paths stay stable when the display title is edited.
const annotationRoots = new Set([
    'dicom_mt8afpnc', 'philips_mrilyv4y', 'unstain_skin_mt865kil',
    'dicom', 'philips', 'unstain(skin)',
]);

export function isAnnotationPath(path) {
    const root = String(path || '').split('/').find(Boolean) || '';
    return annotationRoots.has(root.toLowerCase().replace(/\s/g, ''));
}

export function isAiProject(project) {
    return !isAnnotationPath(project.path || project.name);
}

const breastMarkers = [['IHC(HER2)', 'HER2'], ['IHC(ER,PR)', 'ER / PR'], ['IHC(KI-67)', 'Ki-67']];
const products = [
    {
        family: 'Quanti IHC', title: 'Quanti Breast IHC',
        datasets: breastMarkers,
        summary: 'Quantify four breast markers used in molecular subtyping. Review HER2 membrane staining, ER and PR Allred scores, and the Ki-67 index.',
        review: 'Compare weak and strong staining where adjacent cells receive different grades.',
    },
    {
        family: 'Quanti PD-L1', title: 'Quanti Stomach PDL1',
        datasets: [['IHC(PD-L1)', 'NDPI'], ['leica_pd-l1_st_mqkbqqym', 'Leica']],
        summary: 'The Test C preview shows gastric PD-L1 staining and the tumor and immune cell counts used to calculate the combined positive score (CPS).',
        review: 'Compare cell classifications with the original stain near tumor borders.',
    },
    {
        family: 'Quanti PD-L1', title: 'Quanti Breast PDL1',
        datasets: [['pd-l1_br_mssfc5z7', 'Breast'], ['KP PD-L1(Breast)', 'KP']],
        summary: 'The preview uses Test B to show PD-L1 expression in breast tissue. See how positive tumor and immune cell detections contribute to CPS.',
        review: 'Compare models A, B and C on the same region and inspect cells that change class.',
    },
    {
        family: 'Quanti HE', title: 'Quanti General HE',
        datasets: [['HnE(BR)', 'Breast'], ['HnE(ST)', 'Stomach']],
        summary: 'Explore epithelial, stromal and immune cell populations in breast and stomach H&E slides. Tissue segmentation helps distinguish tumor from benign epithelium.',
        review: 'Compare the overlay with nuclei and surrounding tissue in crowded regions.',
    },
    {
        family: 'Virtual Stain', title: 'VS General IHC', shared: true,
        datasets: breastMarkers,
        summary: 'View a virtual H&E rendering alongside the original IHC slide to examine tissue architecture in the same field.',
        review: 'Follow a gland across the split view and check whether its outline and nuclear detail are preserved.',
    },
];

export function buildCatalog(projects) {
    const available = new Map(projects.filter(isAiProject).map(p => [p.path || p.name, p]));
    const listed = new Set();
    const cards = [];
    for (const product of products) {
        const datasets = [];
        for (const [path, label] of product.datasets) {
            const project = available.get(path);
            if (!project) continue;
            if (product.shared && (!project.info?.project_ai_enabled ||
                !project.info.project_ai_tasks?.some(task => task.model === 'VS IHC'))) continue;
            datasets.push({ path, label, project });
            listed.add(path);
        }
        if (datasets.length) cards.push({ ...product, datasets });
    }
    for (const [path, project] of available) {
        if (listed.has(path)) continue;
        cards.push({
            family: 'Projects', title: project.info?.title || path,
            summary: project.info?.description || 'Open the collection to review slides in AI Viewer.',
            datasets: [{ path, project }],
        });
    }
    return cards;
}

// Products can share a collection. Keep upload destinations independent of display groups.
export const categories = ['Quanti', 'Research', 'Precise', 'Dx'];

export function reviewCatalog(projects) {
    // Keep the legacy Leica collection accessible for slide management and uploads.
    const cards = buildCatalog(projects.filter(project =>
        (project.path || project.name) !== 'leica_pd-l1_st_mqkbqqym'
    )).map(card => ({
        ...card, category: card.family.startsWith('Quanti ') ? 'Quanti' : 'Research',
    }));
    const he = cards.find(card => card.family === 'Quanti HE');
    for (const organ of ['Stomach', 'Breast']) {
        const collection = he?.datasets.find(dataset => dataset.label === organ);
        if (!collection) continue;
        cards.push({
            category: 'Precise', family: 'Precise', precise: organ,
            title: `Precise ${organ} HE`,
            summary: organ === 'Stomach'
                ? 'Review gastric H&E segmentation across ten classes, including diffuse and intestinal tumor regions, gastritis and intestinal metaplasia.'
                : 'Review breast H&E segmentation across seven classes, including invasive and in situ tumor regions, epithelium and stroma.',
            review: 'Compare the color of each tissue class with the original H&E image. Open a slide to inspect each class.',
            datasets: [collection],
        });
    }
    return cards;
}

export function collectionUrl(card, path) {
    return '/ai?path=' + encodeURIComponent(path) + (card.precise ? '&product=precise' : '');
}
