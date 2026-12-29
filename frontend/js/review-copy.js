// Home describes the displayed example. AI Products keeps the product overview.
export const reviewCopy = {
    her2: {
        summary: 'HER2 grades membrane staining in tumor cells from 0+ to 3+. The result shows the most common grade and the mean intensity.',
        review: 'Compare neighboring cells with different grades. Check whether the difference matches the staining along their membranes.',
    },
    'er-pr': {
        summary: 'For ER or PR, the Allred score combines the proportion of positive tumor nuclei with their staining intensity.',
        review: 'Check faint nuclear staining at the boundary between 0+ and 1+. Use Review Other in the viewer to inspect excluded cells.',
    },
    ki67: {
        summary: 'The Ki-67 labeling index is the percentage of counted tumor nuclei that stain positive. Each positive nucleus counts once, regardless of intensity.',
        review: 'Look at crowded areas for missed or duplicate detections. Check whether faintly stained nuclei are counted as positive.',
    },
    'pd-stomach': {
        summary: 'Stomach CPS Test C counts PD-L1-positive tumor and immune cells relative to the number of viable tumor cells in gastric tissue.',
        review: 'Check how Test C separates tumor and immune cells along gland borders. Compare the same area with Tests A and B.',
    },
    'pd-breast': {
        summary: 'Breast CPS Test B uses PD-L1-positive tumor and immune cells to calculate the combined positive score in breast tissue.',
        review: 'Inspect immune cells near tumor nests. Compare Tests A, B and C to see which detections change class.',
    },
    'he-breast': {
        summary: 'Breast H&E combines tissue segmentation and cell detection to show cell populations and estimate stromal TILs near tumor regions.',
        review: 'Check the tumor boundary and the lymphocyte and plasma cell detections in the surrounding stroma.',
    },
    'he-stomach': {
        summary: 'Stomach H&E uses tissue segmentation to distinguish tumor from benign epithelial cells and shows the proportion of each detected cell type.',
        review: 'Follow the gland outlines and check how the model classifies epithelial cells next to stroma.',
    },
    'precise-stomach': {
        summary: 'Precise Stomach HE maps ten tissue classes, including diffuse and intestinal tumor, gastritis and intestinal metaplasia.',
        review: 'Switch between the diffuse and intestinal tumor maps. Compare their boundaries with the gland outlines on the original H&E slide.',
    },
    'precise-breast': {
        summary: 'Precise Breast HE maps seven tissue classes, including invasive tumor, in situ tumor, epithelium and stroma.',
        review: 'View the invasive and in situ maps separately, then compare where their signals overlap along duct boundaries.',
    },
    'vs-her2': {
        summary: 'Compare the original HER2 stain with a virtual H&E rendering of the same tissue.',
        review: 'Follow cell outlines across the split, especially where strong membrane staining surrounds closely packed nuclei.',
    },
    'vs-er-pr': {
        summary: 'Virtual Stain generates an H&E view from an ER or PR slide so you can compare nuclear detail at the same coordinates.',
        review: 'Compare nuclear outlines in areas with both strong and faint ER or PR staining.',
    },
    'vs-ki67': {
        summary: 'Compare the original Ki-67 image with virtual H&E to check how the model preserves nuclear spacing and tissue structure.',
        review: 'Move the split across a cluster of Ki-67-positive nuclei and look for nuclei that merge, shift or disappear.',
    },
};
