// Offline renderer. All requests are intercepted locally, including ES module imports.
const { chromium } = require('playwright-core');
const fs = require('node:fs');
const path = require('node:path');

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
                    const bytes = Uint8Array.from(atob(base64), ch => ch.charCodeAt(0));
                    const img = await createImageBitmap(new Blob([bytes], {type: 'image/jpeg'}));
                    const [left, top] = viewer.sceneToCanvas(x,y);
                    ctx.drawImage(img,left,top,w*viewer.zoom,h*viewer.zoom);
                    img.close();
                }
            }
            const result = {};
            const capture = () => canvas.toDataURL('image/webp',0.94).split(',')[1];
            for (const [view, width] of [['context',2560],['detail',1024]]) {
                viewer.zoom = canvas.width/width;
                ctx.clearRect(0,0,1600,1000);
                await draw(job.tiles);
                result[view+'-before'] = capture();
                if (job.stain.length) {
                    await draw(job.stain);
                } else {
                    const cells = job.cells.filter(c => Math.abs(c.x-job.x)<width/2 && Math.abs(c.y-job.y)<width*5/16);
                    if (!cells.length) throw Error('Empty detection field');
                    viewer._spatialGrid = { query: () => cells, count: () => cells.length };
                    viewer._renderCells(ctx);
                }
                result[view+'-after'] = capture();
            }
            return result;
        },JSON.stringify(job));
        for (const [key,data] of Object.entries(images)) {
            fs.writeFileSync(path.join(job.output,key+'.webp'),Buffer.from(data,'base64'));
        }
    } finally {
        await browser.close();
    }
}
render().catch(error => { console.error(error); process.exitCode=1; });
