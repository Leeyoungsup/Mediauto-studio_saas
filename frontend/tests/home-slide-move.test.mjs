import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const source = await readFile(new URL('../js/home.js', import.meta.url), 'utf8');

test('moving slides refreshes recent cards with the destination path', async () => {
    const cards = [];
    let relativePath = 'project/folder';
    let projectListRefreshes = 0;
    const context = vm.createContext({
        document: {
            createElement: () => ({ querySelector: () => null }),
            getElementById: () => null,
        },
        $recentGrid: {
            set innerHTML(value) { cards.length = 0; },
            appendChild(card) { cards.push(card); },
        },
        authFetch: async () => ({
            json: async () => ({
                recent_slides: [{ filename: 'sample.svs', rel_path: relativePath, last_opened_page: 'ai' }],
            }),
        }),
        postForm: async (path) => {
            assert.equal(path, '/slides/project/move-slides-to-top');
            relativePath = 'project';
            return { moved: ['folder/sample.svs'], skipped: [] };
        },
        loadFolderTree: async () => { projectListRefreshes += 1; },
        getMediaTicket: async () => 'ticket',
        confirm: () => true,
        alert: message => assert.equal(message, 'Moved 1 slide(s).'),
        _buildThumbUrl: () => '',
        _esc: String,
        formatSize: () => '',
        statusBadge: () => '',
        formatTimeAgo: () => '',
        console,
    });
    const recentCards = source.slice(
        source.indexOf('function recentSlideOpenPage('), source.indexOf('function setProjectAiListEnabled('),
    );
    const moveAndDashboard = source.slice(
        source.indexOf('async function moveSlidesToTop('), source.indexOf('function renderProjects('),
    );
    vm.runInContext(recentCards + moveAndDashboard, context);

    await context.loadDashboard();
    assert.equal(cards[0].href, '/ai?slide=sample.svs&path=project%2Ffolder');
    await context.moveSlidesToTop({ name: 'project' }, {});

    assert.equal(projectListRefreshes, 1);
    assert.equal(cards.length, 1);
    assert.equal(cards[0].href, '/ai?slide=sample.svs&path=project');
});
