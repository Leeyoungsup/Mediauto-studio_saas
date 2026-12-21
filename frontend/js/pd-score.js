export const PD_L1_CPS_COLORS = Object.freeze({
    0: '#00ffff',
    1: '#00ff00',
    2: '#ff0000',
    3: '#ff00ff',
    4: '#95a5a6',
});

export function usesFlat5Classes(metadata) {
    const names = metadata.class_names || metadata.classNames || {};
    const schema = metadata.class_schema || metadata.pd_score?.class_schema || metadata.model_runtime?.class_schema;
    const tumorName = String(names[2] || '').trim().toLowerCase().replace(/\s+\(/g, '(');
    return schema === 'pdl1_flat_5class' || ['positive epithelial', 'positive tumor(epithelial)'].includes(tumorName);
}

export function applyPdScoreColors(result, palette) {
    if (!result || !usesFlat5Classes(result)) return result;
    return { ...result, class_colors: { ...(palette || PD_L1_CPS_COLORS), ...result.class_colors } };
}

/** Interpret saved PD-L1 class IDs without reclassifying legacy results. */
export function cpsCounts(counts = {}, metadata = {}) {
    const flat5 = usesFlat5Classes(metadata);
    const positiveTumorId = flat5 ? 2 : 3;
    const positiveImmuneIds = flat5 ? [3] : [4, 5];
    const positiveTumor = Number(counts[positiveTumorId] || 0);
    const positiveImmune = positiveImmuneIds.reduce((sum, id) => sum + Number(counts[id] || 0), 0);
    const negativeTumor = Number(counts[0] || 0);
    const viableTumor = negativeTumor + positiveTumor;
    return { positiveTumor, positiveImmune, negativeTumor, viableTumor,
        positiveTumorId, positiveImmuneIds,
        score: viableTumor ? Math.min(100, (positiveTumor + positiveImmune) / viableTumor * 100) : 0 };
}
