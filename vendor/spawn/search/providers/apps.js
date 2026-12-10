// AppsProvider: searches AppIndex.searchEntries() with rank.ts; id 'apps'.
//
// The display name is scored on its raw form (camelCase word boundaries, e.g. "LibreOffice
// Writer"); the other keys (generic name, full name, keywords, executable, id) count at 60 % and
// the description (Comment=) only as whole words / word prefixes / substrings of a word at 38 %
// (at most 380, below the name-substring band), so an app whose NAME matches always beats one
// that only matches a keyword. Punctuation-only queries match nothing. When the best hit is
// strong (>= 800), results below 25 % of it are dropped (rank.ts rankApps). Usage (Shell.AppUsage via
// AppIndex.usageScore) only breaks ties: up to 6 points, never out of the text-match tier.
//
// Public API:
//   new AppsProvider(index: AppIndex, settings: SpawnSettings, options?: {max?: number, usageOf?: UsageOf})
//        implements SearchProvider; the result cap is max-search-results unless `max` is given;
//        `usageOf(appId)` (0..1) replaces index.usageScore, e.g. to mock usage
//   Always enabled. Activation: ui/util.ts launchApp(app, settings, false), i.e. the same
//   rule as the grid (activate-on-launch: switch to a running app, else open a new window).
import { error } from '../../core/log.js';
import { launchApp } from '../../ui/util.js';
import { maxSearchResults } from '../limit.js';
import { hasAlnum, rankApps } from '../rank.js';
export class AppsProvider {
    id = 'apps';
    title = 'Applications';
    /** In memory and synchronous: answers every keystroke, without the engine's debounce. */
    immediate = true;
    _index;
    _settings;
    _max;
    _usageOf;
    constructor(index, settings, options = {}) {
        this._index = index;
        this._settings = settings;
        this._max = options.max;
        this._usageOf = options.usageOf ?? (id => this._index.usageScore(id));
    }
    isEnabled() {
        return true;
    }
    search(query, token) {
        if (!query.trim() || !hasAlnum(query))
            return [];
        if (!this._index.built)
            this._index.build();
        const ranked = rankApps(query, this._index.searchEntries(), this._max ?? maxSearchResults(this._settings), this._usageOf);
        if (token.cancelled)
            return [];
        return ranked.map(({ item, score }) => {
            const app = item.app;
            return {
                id: item.id,
                providerId: this.id,
                title: item.name,
                description: app.get_description() ?? undefined,
                icon: app.get_icon(),
                score,
                activate: (newWindow = false) => {
                    try {
                        launchApp(app, this._settings, newWindow);
                    }
                    catch (e) {
                        error(`launching ${app.get_id()} failed`, e);
                    }
                },
            };
        });
    }
}
