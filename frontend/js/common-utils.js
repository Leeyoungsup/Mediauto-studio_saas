export function esc(value) {
    return String(value == null ? '' : value)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

export function $(selector) {
    return document.querySelector(selector);
}

export function createFolderIcon() {
    const icon = document.createElement('span');
    icon.className = 'folder-icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.innerHTML = `<svg viewBox="0 0 24 24" width="1em" height="1em" fill="currentColor">
        <path d="M10 4H4a2 2 0 00-2 2v12a2 2 0 002 2h16a2 2 0 002-2V8a2 2 0 00-2-2h-8l-2-2z"/>
    </svg>`;
    return icon;
}

export function normalizeUserRole(role) {
    const value = String(role || '').toLowerCase();
    return ['admin', 'doctor', 'labeler', 'viewer'].includes(value) ? value : 'viewer';
}

export function roleLabel(role) {
    return {
        admin: 'Admin',
        doctor: 'Doctor',
        labeler: 'Labeler',
        viewer: 'Viewer',
    }[normalizeUserRole(role)] || 'Viewer';
}
