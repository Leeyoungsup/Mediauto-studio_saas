import { esc } from './common-utils.js?v=20261204-folder-icon';

// Describe the viewer's calculations. Example counts are illustrative and
// independent of the selected slide, preview crop and confidence settings.
const countsNote = 'Confidence filters change which detections count. Use Formula in the viewer to check the calculation with your slide’s counts.';
const cps = {
    title: 'Combined positive score (CPS)',
    formula: '100 × (positive tumor cells + positive immune cells) / viable tumor cells',
    steps: [
        'The denominator includes positive and negative tumor cells. Only positive immune cells contribute to the numerator. Negative immune cells and cells labeled Other do not contribute.',
        'The viewer caps CPS at 100. If there are no counted tumor cells it displays 0, so check the denominator before interpreting a zero.',
    ],
    example: 'With 12 positive and 88 negative tumor cells, adding 8 positive immune cells gives a CPS of 20.',
    note: countsNote,
};

const markers = {
    'IHC(HER2)': {
        title: 'HER2 · Membrane intensity',
        formula: 'Mean intensity = sum of cell grades / counted tumor cells',
        steps: [
            'The model assigns each counted tumor cell a grade from 0+ to 3+. The first value on the card is the most frequent grade. A tie favors the lower grade.',
            'The number in parentheses is the mean. Each cell contributes 0, 1, 2 or 3 to the sum. Cells graded 0+ still count in the denominator.',
        ],
        example: 'For 10, 20, 50 and 20 cells at grades 0+, 1+, 2+ and 3+, the card reads 2+ (1.80).',
        note: 'This is a summary of model predictions for research review. ' + countsNote,
    },
    'IHC(ER,PR)': {
        title: 'ER / PR · Allred score',
        formula: 'Proportion (0–5) + intensity (0–3) = total (0–8)',
        steps: [
            'For the selected stain, the viewer counts grades 1+ through 3+ as positive. No positive cells gives 0 proportion points. A positive fraction below 1% gives 1 point. At 1%, 10%, 33% and 66% the score rises to 2, 3, 4 and 5.',
            'Intensity uses the mean grade of positive cells only. With no positive cells the score is 0. Averages below 1.5 earn 1 point, averages from 1.5 to below 2.5 earn 2, and averages of at least 2.5 earn 3.',
            'The viewer labels totals of 3 or more Positive and lower totals Negative.',
        ],
        example: 'If 40 of 100 cells are positive and their mean grade is 2, the total is 4 + 2 = 6/8.',
        note: countsNote,
    },
    'IHC(KI-67)': {
        title: 'Ki-67 · Labeling index',
        formula: '100 × positive cells / (positive + negative cells)',
        steps: [
            'Grades 1+, 2+ and 3+ each count as one positive cell. A stronger stain does not increase that cell’s weight. Grade 0 counts as negative.',
            'The viewer displays High at 14% or above and Low below 14%. These labels describe the software’s research settings.',
        ],
        example: 'With 18 positive and 82 negative cells, the labeling index is 18%.',
        note: countsNote,
    },
};

const proportions = {
    title: 'H&E · Cell proportions',
    formula: '100 × cells in one class / all counted cells',
    steps: [
        'The model detects cells, then uses the tissue segmentation to separate tumor and benign epithelial detections. The legend also identifies stromal and immune cell classes.',
        'The percentage describes the mix of counted cells. A large tissue region can have a small cell count if its cells are sparse.',
    ],
    example: 'If 150 of 600 counted cells are lymphocytes, their share is 25%.',
    note: countsNote,
};

const breastStil = {
    title: 'Breast · Estimated stromal TILs',
    formula: '100 × estimated immune cell area / tumor-associated stromal area',
    steps: [
        'The model identifies stroma near segmented tumor, within 500 µm by default. It estimates the area occupied by stromal tumor-infiltrating lymphocytes (sTILs) by multiplying the lymphocyte and plasma cell count there by a configured area per cell.',
        'The estimate is capped at 100%. Without eligible stroma the score is unavailable. The viewer uses the saved tissue analysis, so editing detections does not recalculate this estimate.',
    ],
    example: 'An estimated immune cell area of 0.12 mm² in 2 mm² of eligible stroma gives 6%.',
    note: 'Research estimate. The area per cell requires calibration by a pathologist.',
};

const stain = {
    title: 'Virtual H&E · Image comparison',
    formula: 'Original IHC and virtual H&E at the same coordinates',
    steps: [
        'The model predicts an H&E-like appearance from the selected IHC image. Use the split view to follow the same gland, nucleus or tissue edge on both sides.',
        'Target resolution controls the sampling scale. A smaller µm/px value represents a finer grid. Check for structures that disappear, shift or appear only in the generated image.',
    ],
    note: 'The output is a generated image. Virtual Stain does not calculate marker scores.',
};

function tissueGuide(organ) {
    const breast = organ === 'Breast';
    return {
        title: organ + ' · Tissue probability maps',
        formula: breast ? 'All tumor = Tumor + Invasive + In situ' : 'All tumor = Tumor + Diffuse + Intestinal',
        steps: [
            'At each location the model predicts a probability for each tissue class. Overlapping patches contribute more near their centers to smooth the transitions.',
            'All tumor adds the three tumor probabilities at each location. A higher value means stronger model support for tumor there. It does not measure the fraction of the slide occupied by tumor.',
            'Use Only to see one class on a 0–100% scale. All classes blends tissue colors by probability and keeps the background transparent.',
        ],
        example: 'If the three tumor probabilities at one location are 10%, 45% and 5%, All tumor shows 60% there.',
        note: 'The map describes tissue regions. For individual cell counts, open Quanti General HE.',
    };
}

export function guidesFor(card, path) {
    const datasets = card.datasets.filter(item => !path || item.path === path);
    if (!datasets.length) return [];
    switch (card.family) {
        case 'Quanti IHC': return datasets.map(item => markers[item.path]).filter(Boolean);
        case 'Quanti PD-L1': return [cps];
        case 'Quanti HE': return datasets.some(item => item.path === 'HnE(BR)') ? [proportions, breastStil] : [proportions];
        case 'Precise': return [tissueGuide(card.precise)];
        case 'Virtual Stain': return [stain];
        default: return [];
    }
}

export function modelGuide(card, path) {
    const guides = guidesFor(card, path);
    if (!guides.length) return '';
    return `<div class="model-guide">${guides.map(guide => `
        <details>
            <summary>
                <strong>${esc(guide.title)}</strong>
                <span>${esc(guide.formula)}</span>
            </summary>
            <div class="guide-body">
                ${guide.steps.map(step => `<p>${esc(step)}</p>`).join('')}
                ${guide.example ? `<p class="guide-example"><b>Illustrative example</b> ${esc(guide.example)}</p>` : ''}
                <p class="guide-note">${esc(guide.note)}</p>
            </div>
        </details>`).join('')}</div>`;
}
