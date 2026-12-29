export function bindSlideSelection(slideList) {
    let active = false;
    let startX = 0;
    let startY = 0;
    let rectangle = null;
    const baseline = new Set();

    slideList.addEventListener('mousedown', (e) => {
        if (e.button !== 0) return;
        if (e.target.closest('.slide-list-item')) return;
        const panel = slideList.getBoundingClientRect();
        if (e.clientX < panel.left || e.clientX > panel.right) return;

        active = true;
        startX = e.clientX;
        startY = e.clientY;

        if (e.ctrlKey || e.metaKey || e.shiftKey) {
            slideList.querySelectorAll('.slide-list-item.selected').forEach(item => baseline.add(item));
        } else {
            slideList.querySelectorAll('.slide-list-item.selected').forEach(el => el.classList.remove('selected'));
        }

        rectangle = document.createElement('div');
        rectangle.className = 'slide-marquee-rect';
        rectangle.style.left = `${startX}px`;
        rectangle.style.top = `${startY}px`;
        rectangle.style.width = '0px';
        rectangle.style.height = '0px';
        document.body.appendChild(rectangle);
        e.preventDefault();
    });

    window.addEventListener('mousemove', (e) => {
        if (!active || !rectangle) return;
        const x = Math.min(e.clientX, startX);
        const y = Math.min(e.clientY, startY);
        const w = Math.abs(e.clientX - startX);
        const h = Math.abs(e.clientY - startY);
        rectangle.style.left = `${x}px`;
        rectangle.style.top = `${y}px`;
        rectangle.style.width = `${w}px`;
        rectangle.style.height = `${h}px`;

        const rectBox = { left: x, top: y, right: x + w, bottom: y + h };
        const items = slideList.querySelectorAll('.slide-list-item:not(.folder-item)');
        for (const el of items) {
            const r = el.getBoundingClientRect();
            const intersects = !(r.right < rectBox.left || r.left > rectBox.right ||
                                     r.bottom < rectBox.top || r.top > rectBox.bottom);
            if (intersects || baseline.has(el)) {
                el.classList.add('selected');
            } else {
                el.classList.remove('selected');
            }
        }
    });

    window.addEventListener('mouseup', () => {
        if (!active) return;
        active = false;
        baseline.clear();
        if (rectangle) { rectangle.remove(); rectangle = null; }
    });
}
