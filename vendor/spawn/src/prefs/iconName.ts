// Friendly text for an icon setting value (pure, no GTK): the icon picker and the Button page show
// "Spawn (default)" instead of "icon-apps-symbolic.svg".
//
// Public API:
//   friendlyIconName(value): string   file name / themed name / absolute path -> short capitalised label

/** The bundled default panel icon (schema default of menu-button-icon). */
const DEFAULT_ICON = 'icon-apps-symbolic';

/**
 * 'distro-fedora.svg' -> 'Fedora', 'icon-foo-symbolic' -> 'Foo', 'icon-apps-symbolic' -> 'Spawn (default)',
 * '/home/me/logo.png' -> 'logo.png'.
 */
export function friendlyIconName(value: string): string {
    if (value.includes('/'))
        return value.slice(value.lastIndexOf('/') + 1) || value;
    if (value.replace(/\.svg$/i, '') === DEFAULT_ICON)
        return 'Spawn (default)';
    const words = value
        .replace(/\.svg$/i, '')
        .replace(/-symbolic$/, '')
        .replace(/^(distro|icon)-/, '')
        .replace(/[-_.]+/g, ' ')
        .trim();
    if (words === '')
        return value;
    return words.charAt(0).toUpperCase() + words.slice(1);
}
