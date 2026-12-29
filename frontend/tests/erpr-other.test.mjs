import assert from 'node:assert/strict';
import test from 'node:test';
import { AiViewer } from '../js/ai-viewer.js';

const polygon = [[0, 0], [90, 0], [90, 90], [0, 90]];
function setup() {
    const viewer = Object.assign(Object.create(AiViewer.prototype), {
        detectionCells: [], classConfidence: { 0: 0.22 }, defaultConfidence: 0.30,
        classVisibility: {}, canEditDetectionResults: true,
        _undoStack: [], _redoStack: [], _maxUndo: 50,
        zoom: 1, slideInfo: { mpp: 0.263 }, _viewW: 100, _viewH: 100,
        viewCenterX: 50, viewCenterY: 50,
        requestRender() {}, _buildHeatmapCache() {},
        sceneToCanvas: (x, y) => [x, y],
    });
    viewer.setHiddenDetectionResults([0.02, 0.22, 0.7, 0.8].map((confidence, i) =>
        ({ x: [5, 20, 50, 120][i], y: 25, class_id: 4, confidence })));
    return viewer;
}

test('ER/PR Other review draws and selects the same cells without including them in counts', () => {
    const viewer = setup();
    assert.equal(viewer.reviewOther, false);
    assert.deepEqual(viewer._findHiddenCellsInPolygon(polygon), [2]);
    viewer.reviewOther = true;
    const x = [];
    viewer._renderOtherReview({
        save() {}, restore() {}, beginPath() {}, moveTo() {}, arc(cx) { x.push(cx); }, stroke() {},
    });
    assert.deepEqual(x, [20, 50]);
    assert.deepEqual(viewer._findHiddenCellsInPolygon(polygon), [1, 2]);
    assert.equal(viewer.detectionCells.length, 0);
    assert.ok(viewer.hiddenDetectionCells.every(cell => cell.exclude_from_score));
    viewer.classConfidence[0] = 0.5;
    assert.deepEqual(viewer._findHiddenCellsInPolygon(polygon), [2]);
    viewer.zoom = 0.01;
    assert.deepEqual(viewer._findHiddenCellsInPolygon(polygon), []);
    viewer.setHiddenDetectionResults([]);
    assert.equal(viewer.reviewOther, false);
});

test('only a permitted edit moves selected Other cells into 0+ and undo restores them', () => {
    const viewer = setup();
    viewer.reviewOther = true;
    const selected = viewer._findHiddenCellsInPolygon(polygon);
    viewer.canEditDetectionResults = false;
    assert.deepEqual(viewer.promoteHiddenCells(selected, 0), []);
    viewer.canEditDetectionResults = true;
    viewer.promoteHiddenCells(selected, 0, 'ER/PR 0+');
    assert.deepEqual(viewer.detectionCells.map(c => c.class_id), [0, 0]);
    assert.equal(viewer.hiddenDetectionCells.length, 2);
    assert.equal(viewer.undoCellEdit(), true);
    assert.equal(viewer.detectionCells.length, 0);
    assert.deepEqual(viewer._findHiddenCellsInPolygon(polygon), selected);
});
