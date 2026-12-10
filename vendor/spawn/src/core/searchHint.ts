// Which sources the search box can currently find, so its hint text never promises more than is switched on.
// Pure, so the unit tests can run it without the shell.
//
// Public API:
//   searchHintKind(windows, files): 'apps' | 'apps-windows' | 'apps-files' | 'apps-windows-files'

export type SearchHintKind = 'apps' | 'apps-windows' | 'apps-files' | 'apps-windows-files';

/** `windows` / `files`: the search-provider-open-windows / search-provider-recent-files switches. */
export function searchHintKind(windows: boolean, files: boolean): SearchHintKind {
    if (windows && files)
        return 'apps-windows-files';
    if (windows)
        return 'apps-windows';
    return files ? 'apps-files' : 'apps';
}
