// Offline renderer. All requests are intercepted locally, including ES module imports.
const { chromium } = require('playwright-core');
const fs = require('node:fs');
const path = require('node:path');

// Keep the class key with its exact offline render, including custom PD-L1 colors.
// WebP readers skip unknown RIFF chunks. No slide identifiers are embedded.
function withLegend(webp, legend) {
    const data = Buffer.from(JSON.stringify(legend));
    const chunk = Buffer.alloc(8 + data.length + (data.length % 2));
    chunk.write('MCLS');
    chunk.writeUInt32LE(data.length, 4);
    data.copy(chunk, 8);
    const output = Buffer.concat([webp, chunk]);
    output.writeUInt32LE(output.length - 8, 4);
    return output;
}

async function render() {
    const job = JSON.parse(fs.readFileSync(0, 'utf8'));
    const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN || '/usr/bin/google-chrome' });
    try {
        const page = await browser.newPage();
        page.on('pageerror', e => console.error(e.message));
        page.on('crash', () => console.error('Renderer crashed'));
        await page.route('**/*', route => {
            const url = new URL(route.request().url());
            if (url.pathname === '/') return route.fulfill({contentType:'text/html', body:'<!doctype html>'});
            if (/^\/[\w-]+\.js$/.test(url.pathname)) {
                return route.fulfill({path: path.join(__dirname, '../../frontend/js', url.pathname)});
            }
            return route.abort();
        });
        await page.goto('http://localhost/');
        const images = await page.evaluate(async serialized => {
            const job = JSON.parse(serialized);
            const { TileViewer } = await import('/tile-viewer.js');
            const canvas = document.createElement('canvas');
            canvas.width = 1600;
            canvas.height = 1000;
            const ctx = canvas.getContext('2d');
            const viewer = Object.assign(Object.create(TileViewer.prototype), {
                _viewW: canvas.width, _viewH: canvas.height,
                viewCenterX: job.x, viewCenterY: job.y, slideInfo: { mpp: job.mpp },
                classColorOverride: job.colors, classVisibility: {}, classConfidence: {},
            });
            async function draw(tiles) {
                for (const [x,y,w,h,base64] of tiles) {
                    const [left, top] = viewer.sceneToCanvas(x,y);
                    const [right, bottom] = viewer.sceneToCanvas(x+w,y+h);
                    if (left >= canvas.width || top >= canvas.height || right <= 0 || bottom <= 0) continue;
                    const bytes = Uint8Array.from(atob(base64), ch => ch.charCodeAt(0));
                    const img = await createImageBitmap(new Blob([bytes], {type: 'image/jpeg'}));
                    ctx.drawImage(img, Math.round(left), Math.round(top),
                        Math.round(right)-Math.round(left), Math.round(bottom)-Math.round(top));
                    img.close();
                }
            }
            let heatmap;
            let legend = Object.entries(job.labels).map(([id, name]) => [name, job.colors[id]]);
            if (Object.keys(job.heatmaps).length) {
                const { colors, tissueChannels, addProbabilityMap } = await import('/precise-panel.js');
                legend = [['Background', 'transparent']];
                let scratch;
                for (const name of tissueChannels(Object.keys(job.heatmaps))) {
                    const img = new Image();
                    img.src = 'data:image/png;base64,' + job.heatmaps[name];
                    await img.decode();
                    if (!heatmap) {
                        heatmap = new OffscreenCanvas(img.width, img.height);
                        scratch = new OffscreenCanvas(img.width, img.height).getContext('2d');
                    }
                    if (!colors[name]) throw Error('Unknown Precise class ' + name);
                    addProbabilityMap(heatmap.getContext('2d'), scratch, img, colors[name]);
                    legend.push([name, colors[name]]);
                }
            }
            const result = {legend};
            const capture = () => canvas.toDataURL('image/webp',0.94).split(',')[1];
            for (const [view, {width, tiles}] of Object.entries(job.views)) {
                viewer.zoom = canvas.width/width;
                ctx.clearRect(0,0,1600,1000);
                await draw(tiles);
                result[view+'-before'] = capture();
                if (heatmap) {
                    const [left, top] = viewer.sceneToCanvas(0,0);
                    ctx.save();
                    ctx.globalAlpha = 0.75;
                    ctx.imageSmoothingEnabled = true;
                    const scale = job.downsample * viewer.zoom;
                    ctx.drawImage(heatmap, left, top, heatmap.width * scale, heatmap.height * scale);
                    ctx.restore();
                } else if (job.stain.length) {
                    await draw(job.stain);
                } else {
                    const cells = job.cells.filter(c => Math.abs(c.x-job.x)<width/2 && Math.abs(c.y-job.y)<width*5/16);
                    if (!cells.length) throw Error('Empty detection field');
                    viewer.detectionCells = cells;
                    viewer._spatialGrid = {
                        query: () => cells, count: () => cells.length,
                        forEach: (x0, y0, x1, y1, visit) => cells.forEach(visit),
                    };
                    // The viewer's dense mode replaces pixels on a separate overlay.
                    const overlay = new OffscreenCanvas(canvas.width, canvas.height);
                    viewer._renderCells(overlay.getContext('2d'));
                    ctx.drawImage(overlay, 0, 0);
                }
                result[view+'-after'] = capture();
            }
            return result;
        },JSON.stringify(job));
        for (const [key,data] of Object.entries(images)) {
            if (key === 'legend') continue;
            const webp = Buffer.from(data, 'base64');
            const includeKey = key.endsWith('-after') && images.legend.length;
            fs.writeFileSync(path.join(job.output, key + '.webp'), includeKey ? withLegend(webp, images.legend) : webp);
        }
    } finally {
        await browser.close();
    }
}
render().catch(error => { console.error(error); process.exitCode=1; });
