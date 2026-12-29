import assert from 'node:assert/strict';
import test from 'node:test';
import { createProjectGate } from '../js/project-gate.js';

function element(tagName = 'div') {
    return {
        tagName: tagName.toUpperCase(),
        children: [], dataset: {}, value: '',
        classList: { add() {}, remove() {} },
        addEventListener(type, handler) { this[type] = handler; },
        setAttribute(key, value) { this[key] = value; },
        appendChild(child) { this.children.push(child); },
        append(...items) { this.children.push(...items); },
        set innerHTML(html) { this.children.length = 0; },
    };
}

for (const annotation of [false, true]) {
    test((annotation ? 'annotation' : 'AI') + ' workspace filters and opens the correct project', t => {
        const nodes = new Map();
        function get(selector) {
            if (!nodes.has(selector)) nodes.set(selector, element(selector.endsWith('search') ? 'input' : 'select'));
            return nodes.get(selector);
        }
        globalThis.document = {
            body: element(), documentElement: element(), createElement: element, querySelector: get,
        };
        t.after(() => { delete globalThis.document; });
        const projects = [
            { name: 'A', ai_analyzed_count: 1, annotation_count: 7, info: { title: 'Case 2' } },
            { name: 'B', ai_analyzed_count: 9, reviewed_count: 1, info: { title: 'Case 10' } },
        ];
        let selected;
        const gate = createProjectGate({
            getProjects: () => projects,
            metrics: [{ key: annotation ? 'annotation' : 'ai', label: 'Count' }],
            actions: annotation ? (cell, project) => { cell.textContent = project.name; } : null,
            enter: path => { selected = path; },
            onReady() {},
        });
        const list = get('#project-gate-list');
        const search = get('#project-gate-search');
        get('#project-gate-page-size').value = '1';
        gate.show();
        assert.equal(list.children.length, 2);
        assert.equal(list.children[1].dataset.path, 'A');
        get('#project-gate-pager').children[0].children[3].click();
        assert.equal(list.children[1].dataset.path, 'B');
        list.children[0].children[4].click();
        assert.equal(list.children[1].dataset.path, annotation ? 'A' : 'B');
        search.value = 'CASE 10';
        search.input();
        const row = list.children[1];
        assert.equal(row.children[4].textContent, annotation ? 1 : 9);
        if (annotation) row.keydown({ target: row, key: 'Enter', preventDefault() {} });
        else row.click();
        assert.equal(selected, 'B');
        gate.hide();
        assert.equal(get('#project-gate').hidden, true);
    });
}
