// Offline result images carry only their [class label, display color] pairs.
// Older WebP snapshots and virtual stains have no class key.
export function readLegend(buffer) {
    const view = new DataView(buffer);
    const size = view.byteLength;
    if (size < 12 || view.getUint32(0) !== 0x52494646 || view.getUint32(8) !== 0x57454250) return [];
    for (let i = 12; i + 8 <= size;) {
        const length = view.getUint32(i + 4, true);
        if (i + 8 + length > size) return [];
        if (view.getUint32(i) === 0x4d434c53) { // MCLS
            if (length > 16384) return [];
            try {
                const entries = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, i + 8, length)));
                return entries.filter(([label, color]) =>
                    typeof label === 'string' && /^(transparent|#[0-9a-f]{6})$/i.test(color));
            } catch {
                return [];
            }
        }
        i += 8 + length + length % 2;
    }
    return [];
}

export function displayLegend(container, entries) {
    container.replaceChildren();
    container.hidden = !entries.length;
    for (const [label, color] of entries) {
        const item = document.createElement('li');
        const dot = document.createElement('i');
        dot.style.backgroundColor = color;
        item.append(dot, color === 'transparent' ? label + ' (transparent)' : label);
        container.append(item);
    }
}
