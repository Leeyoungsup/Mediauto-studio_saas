import { authFetch } from './project-session.js?v=20261229-catalog';

// Reuse authenticated JPEGs across product and dataset changes on this page.
const previews = new Map();

export async function loadProductCover(path) {
    if (!previews.has(path)) {
        previews.set(path, authFetch('/slides/product-cover?project=' + encodeURIComponent(path))
            .then(res => res?.ok ? res.blob() : null)
            .then(blob => blob?.type === 'image/jpeg' ? URL.createObjectURL(blob) : null)
            .catch(() => null));
    }
    const url = await previews.get(path);
    if (!url) previews.delete(path);
    return url;
}
