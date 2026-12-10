export const MAX_RESULTS_MIN = 1;
export const MAX_RESULTS_MAX = 50;
export function clampMaxResults(value) {
    const n = Math.trunc(Number(value));
    if (!Number.isFinite(n))
        return MAX_RESULTS_MIN;
    return Math.min(MAX_RESULTS_MAX, Math.max(MAX_RESULTS_MIN, n));
}
export function maxSearchResults(settings) {
    return clampMaxResults(settings.get('max-search-results'));
}
