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

const products = [
    {
        family: 'Quanti PD-L1', title: 'Breast', image: 5,
        datasets: [['pd-l1_br_mssfc5z7', 'Breast'], ['KP PD-L1(Breast)', 'KP']],
        summary: 'Explore how PD-L1 models classify tumor and immune cells in breast tissue.',
        review: 'Compare A, B and C on the same region. Which cells change class?',
    },
    {
        family: 'Quanti PD-L1', title: 'Stomach', image: 6,
        datasets: [['IHC(PD-L1)', 'NDPI'], ['leica_pd-l1_st_mqkbqqym', 'Leica']],
        summary: 'Review gastric PD-L1 staining across two slide collections.',
        review: 'Check the tumor boundary and nearby immune cells against the original stain.',
    },
    {
        family: 'Quanti IHC', title: 'ER / PR', image: 2,
        datasets: [['IHC(ER,PR)']],
        summary: 'Inspect estrogen and progesterone receptor staining in breast tissue.',
        review: 'Compare weakly stained nuclei with the positive and negative detections.',
    },
    {
        family: 'Quanti IHC', title: 'HER2', image: 3,
        datasets: [['IHC(HER2)']],
        summary: 'Explore the pattern and intensity of HER2 membrane staining in breast tissue.',
        review: 'Check how the overlay follows faint or incomplete membrane staining.',
    },
    {
        family: 'Quanti IHC', title: 'Ki-67', image: 4,
        datasets: [['IHC(KI-67)']],
        summary: 'Review Ki-67 positive and negative nuclei in breast tissue.',
        review: 'Inspect crowded areas for missed or duplicated nuclei before comparing counts.',
    },
    {
        family: 'Quanti HE', title: 'Breast', image: 0,
        datasets: [['HnE(BR)']],
        summary: 'Explore tissue regions and cell detections on breast H&E slides.',
        review: 'Follow the boundary between epithelial tissue and surrounding stroma.',
    },
    {
        family: 'Quanti HE', title: 'Stomach', image: 1,
        datasets: [['HnE(ST)']],
        summary: 'Explore gastric glands and surrounding tissue on H&E slides.',
        review: 'Compare the overlay with gland outlines in densely packed areas.',
    },
];

export function buildCatalog(projects) {
    const remaining = new Map(projects.filter(isAiProject).map(p => [p.path || p.name, p]));
    const cards = [];
    for (const product of products) {
        const datasets = [];
        for (const [path, label] of product.datasets) {
            const project = remaining.get(path);
            if (!project) continue;
            datasets.push({ path, label, project });
            remaining.delete(path);
        }
        if (datasets.length) cards.push({ ...product, datasets });
    }
    for (const [path, project] of remaining) {
        cards.push({
            family: 'Projects', title: project.info?.title || path,
            summary: project.info?.description || 'Open the collection to review slides in AI Viewer.',
            datasets: [{ path, project }],
        });
    }
    return cards;
}
