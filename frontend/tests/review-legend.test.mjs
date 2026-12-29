import assert from 'node:assert/strict';
import test from 'node:test';
import { readLegend } from '../js/review-legend.js';
import { tissueChannels, colors } from '../js/precise-panel.js';

test('the class key comes from the displayed WebP, independent of current settings', () => {
    const entries = [['Background', 'transparent'], ['Immune', '#ff00ff']];
    const json = new TextEncoder().encode(JSON.stringify(entries));
    const data = new Uint8Array(30 + json.length + json.length % 2);
    const view = new DataView(data.buffer);
    data.set(Buffer.from('RIFF'));
    view.setUint32(4, data.length - 8, true);
    data.set(Buffer.from('WEBPVP8 '), 8);
    view.setUint32(16, 1, true);
    data.set(Buffer.from('MCLS'), 22);
    view.setUint32(26, json.length, true);
    data.set(json, 30);
    assert.deepEqual(readLegend(data.buffer), entries);
    assert.deepEqual(readLegend(data.buffer.slice(0,22)), []);
    assert.deepEqual(readLegend(data.buffer.slice(0,31)), []);
});

test('all stomach tissue probabilities have distinct colors and exclude the tumor aggregate', () => {
    const tissues = tissueChannels(['Background', 'All tumor', 'Stroma', 'Muscle', 'Immune',
        'Epithelium', 'Gastritis', 'Intestinal metaplasia', 'Tumor', 'Diffuse', 'Intestinal']);
    assert.equal(tissues.length, 9);
    assert.equal(new Set(tissues.map(name => colors[name])).size, 9);
    for (const name of tissues) assert.match(colors[name], /^#[a-f0-9]{6}$/i);
});
