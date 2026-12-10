// Checks a command typed into the "Add Command" dialog, the way the runner finds programs.
//
// Public API:
//   commandHint(command: string, find?: (program: string) => boolean): string | null
//     null when the first word is a program that can be run, else "No program called “foo” was found".
//     `find` defaults to the real PATH / file lookup (tests pass their own).

import GLib from 'gi://GLib';

function realFind(program: string): boolean {
    if (program.includes('/'))
        return GLib.file_test(program, GLib.FileTest.IS_EXECUTABLE) && !GLib.file_test(program, GLib.FileTest.IS_DIR);
    return GLib.find_program_in_path(program) !== null;
}

/** The program a command starts with: its first shell word ('' when there is none or the quoting is unfinished). */
export function firstWord(command: string): string {
    const text = command.trim();
    if (text === '')
        return '';
    try {
        const [ok, argv] = GLib.shell_parse_argv(text);
        return ok ? argv?.[0] ?? '' : '';
    } catch {
        return '';
    }
}

export function commandHint(command: string, find: (program: string) => boolean = realFind): string | null {
    const program = firstWord(command);
    if (program === '' || /^[A-Za-z_][A-Za-z0-9_]*=/.test(program) || program.startsWith('~') || program.startsWith('$'))
        return null; // empty, an env assignment, or something the shell expands: do not guess
    return find(program) ? null : `No program called “${program}” was found`;
}
