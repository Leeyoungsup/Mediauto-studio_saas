export async function runPdL1Comparison({ api, models, slideId, roi, signal, wait, onStatus, onResult }) {
    return Promise.all(models.map(async (model) => {
        let taskId;
        try {
            signal.throwIfAborted();
            ({ task_id: taskId } = await api.startPdScore(slideId, roi, model));
            signal.throwIfAborted();
            onStatus(model, 'Queued');
            while (!signal.aborted) {
                await wait(1000);
                signal.throwIfAborted();
                const status = await api.getTaskStatus(taskId, { signal });
                if (status.status === 'completed') {
                    onStatus(model, 'Loading results');
                    const result = await api.getTaskResult(taskId, null, { signal });
                    signal.throwIfAborted();
                    onResult(model, result);
                    return true;
                }
                if (status.status === 'error') throw new Error(status.error || 'PD-L1 detection failed');
                if (status.status === 'cancelled') {
                    onStatus(model, 'Cancelled');
                    return false;
                }
                onStatus(model, status.status === 'queued' ? 'Queued' : `Running ${status.progress || 0}%`);
            }
        } catch (error) {
            if (!signal.aborted) onStatus(model, 'Failed', error.message);
        } finally {
            if (signal.aborted && taskId) {
                await api.cancelTask(taskId).catch(error => console.warn('PD-L1 comparison cancellation failed', error));
            }
        }
        return false;
    }));
}
