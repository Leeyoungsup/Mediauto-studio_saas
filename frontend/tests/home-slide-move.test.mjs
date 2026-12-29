import assert from 'node:assert/strict';
import test from 'node:test';
import { setImmediate as nextTurn } from 'node:timers/promises';

// Exercise the actual page modules with an isolated, in-memory slide inventory.
test('moving slides refreshes the project list and recent cards on returning Home', async t => {
    const nodes = new Map();
    const listeners = new Map();
    const actions = [];
    const notifications = [];
    let relativePath = 'project/folder';
    let projectRequests = 0;
    function element() {
        return {
            children: [], style: {},
            set innerHTML(html) { this.children.length = 0; },
            appendChild(child) { this.children.push(child); },
            addEventListener(type, fn) { this[type] = fn; },
            querySelector(selector) {
                if (selector === '.project-actions-cell') return { appendChild: child => actions.push(child) };
                return null;
            },
            querySelectorAll: () => [],
        };
    }
    function byId(id) {
        if (!nodes.has(id)) nodes.set(id, element());
        return nodes.get(id);
    }
    const fixture = {
        document: { getElementById: byId, createElement: element, querySelectorAll: () => [] },
        window: {
            MediautoHeader: { render() {} },
            addEventListener: (name, fn) => listeners.set(name, fn),
        },
        localStorage: { getItem: key => key === 'user' ? '{"str_role":"admin"}' : 'token' },
        confirm: () => true,
        alert: message => notifications.push(message),
        fetch: async (path, options) => {
            if (path === '/api/slides/project/move-slides-to-top') {
                assert.equal(options.body.get('name'), 'project');
                relativePath = 'project';
                return Response.json({ moved: ['folder/sample.svs'], skipped: [] });
            }
            if (path === '/api/slides/projects') {
                projectRequests++;
                return Response.json({ projects: [{ name: 'project', folder_count: 1 }] });
            }
            if (path === '/api/slides/dashboard') {
                return Response.json({
                    recent_slides: [{ filename: 'sample.svs', rel_path: relativePath, last_opened_page: 'ai' }],
                });
            }
            if (path === '/api/auth/media-ticket') return Response.json({ str_token: 'ticket' });
            throw new Error(path);
        },
    };
    for (const [key, value] of Object.entries(fixture)) {
        const original = Object.getOwnPropertyDescriptor(globalThis, key);
        Object.defineProperty(globalThis, key, { configurable: true, value });
        t.after(() => original ? Object.defineProperty(globalThis, key, original) : delete globalThis[key]);
    }

    await import('../js/home.js');
    await nextTurn();
    const grid = byId('recent-grid');
    assert.equal(grid.children[0].href, '/ai?slide=sample.svs&path=project%2Ffolder');
    await import('../js/projects.js');
    await nextTurn();
    const before = projectRequests;
    await actions.find(button => button.textContent === 'Move Slides to Top Level').click();
    assert.equal(projectRequests, before + 1);
    assert.deepEqual(notifications, ['Moved 1 slide(s).']);
    listeners.get('pageshow')({ persisted: true });
    await nextTurn();
    assert.equal(grid.children[0].href, '/ai?slide=sample.svs&path=project');
});
