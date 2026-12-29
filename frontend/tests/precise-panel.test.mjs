import assert from 'node:assert/strict';
import test from 'node:test';
import { toggleMap } from '../js/precise-panel.js';

test('tissue maps can be selected together or cleared individually', () => {
    const first = new Set(['All tumor']);
    const both = toggleMap(first, 'Stroma', true);
    assert.deepEqual(both, new Set(['All tumor', 'Stroma']));
    assert.deepEqual(first, new Set(['All tumor']));
    const single = toggleMap(both, 'All tumor', false);
    assert.deepEqual(single, new Set(['Stroma']));
    assert.equal(toggleMap(single, 'Stroma', false).size, 0);
});

test('All tumor and its parts never double count the same probability', () => {
    for (const subtype of ['Invasive', 'In situ', 'Diffuse', 'Intestinal', 'Tumor']) {
        const initial = new Set(['Immune', 'All tumor']);
        const parts = toggleMap(initial, subtype, true);
        assert.deepEqual(parts, new Set(['Immune', subtype]));
        assert.deepEqual(toggleMap(toggleMap(parts, 'Tumor', true), 'All tumor', true), initial);
    }
});
