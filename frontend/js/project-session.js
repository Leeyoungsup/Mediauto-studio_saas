import { isAiProject } from './product-data.js?v=20261229-pdl1-group';
// Shared session and API calls for the dashboard and project list.
const accessToken = localStorage.getItem('access_token');

export function startProjectPage(active) {
    if (!accessToken) {
        location.href = '/login';
        return null;
    }
    let user;
    try { user = JSON.parse(localStorage.getItem('user')); } catch { /* no cached user */ }
    window.MediautoHeader.render({ active, user });
    return user || { str_role: 'viewer' };
}

export async function authFetch(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    headers['Authorization'] = `Bearer ${accessToken}`;
    headers['X-Requested-With'] = 'XMLHttpRequest';
    const res = await fetch(`/api${path}`, { ...options, headers });
    if (res.status === 401) {
        localStorage.clear();
        location.href = '/login';
        return null;
    }
    return res;
}

export async function fetchProjects() {
    const response = await authFetch('/slides/projects');
    if (!response) return [];
    if (!response.ok) throw new Error('Failed to load projects');
    const data = await response.json();
    return (data.projects || []).filter(isAiProject);
}
