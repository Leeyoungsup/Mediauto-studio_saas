import { showReviewProducts } from './review-home.js?v=20261229-pdl1-group';
import { startProjectPage, fetchProjects } from './project-session.js?v=20261229-pdl1-group';
import { renderProjectDashboardCharts } from './project-charts.js?v=20261229-projects';

async function loadProducts() {
    try {
        const projects = await fetchProjects();
        renderProjectDashboardCharts(projects);
        showReviewProducts(projects);
    } catch {
        document.getElementById('review-feature').textContent = 'Failed to load products';
        document.getElementById('project-dashboard-charts').textContent = 'Failed to load projects';
    }
}

const user = startProjectPage('home');
if (user) {
    const upload = document.getElementById('quick-upload');
    upload.hidden = user.str_role === 'viewer';
    upload.addEventListener('click', () => {
        window.open('/upload', 'upload_popup', 'width=560,height=640,resizable=yes,scrollbars=yes');
    });
    window.addEventListener('message', event => {
        if (event.data?.type === 'upload-complete') loadProducts();
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted) loadProducts();
    });
    loadProducts();
}
