.pragma library
// What Spawn's and Dash to Panel's structured values mean, for people: names for the ids Spawn
// keeps in its lists (src/core/constants.ts: ShortcutId, ContextMenuId, PowerType, CategoryLink)
// and for Dash to Panel's hover animation types. The app shows these names; it writes the ids.

// Spawn's built-in entries: id -> [name, glyph, which lists take it]
// d: directory-shortcuts, a: application-shortcuts, c: context-menu-items
var BUILTIN = {
    "Spawn_Home": ["Home", "house", "d"],
    "Spawn_Documents": ["Documents", "folder-open", "d"],
    "Spawn_Downloads": ["Downloads", "download", "d"],
    "Spawn_Music": ["Music", "music", "d"],
    "Spawn_Pictures": ["Pictures", "scan", "d"],
    "Spawn_Videos": ["Videos", "video", "d"],
    "Spawn_Computer": ["Computer", "monitor", "d"],
    "Spawn_Network": ["Network", "wifi", "d"],
    "Spawn_Recent": ["Recent files", "history", "d"],
    "Spawn_Software": ["Software", "package", "ac"],
    "Spawn_ActivitiesOverview": ["Activities overview", "layers-2", "ac"],
    "Spawn_ShowAllApplications": ["All apps", "layout-panel-left", "ac"],
    "Spawn_RunCommand": ["Run a command", "terminal", "ac"],
    "Spawn_ShowDesktop": ["Show desktop", "minimize-2", "ac"],
    "Spawn_PowerOptions": ["Power options", "power", "ac"],
    "Spawn_Lock": ["Lock", "shield", "ac"],
    "Spawn_LogOut": ["Log out", "log-out", "ac"],
    "Spawn_Suspend": ["Suspend", "timer", "ac"],
    "Spawn_Restart": ["Restart", "refresh-cw", "ac"],
    "Spawn_PowerOff": ["Power off", "power", "ac"],
    "Spawn_HybridSleep": ["Hybrid sleep", "timer", "ac"],
    "Spawn_Hibernate": ["Hibernate", "timer", "ac"],
    "Spawn_SwitchUser": ["Switch user", "house", "ac"],
    "Spawn_Settings": ["Spawn settings", "settings-2", "c"],
    "Spawn_PanelExtensionSettings": ["Panel settings", "sliders-horizontal", "c"],
    "Spawn_OpenRunner": ["Open the runner", "search", "c"],
    "Spawn_Separator": ["Separator", "minus", "dac"],
    "Spawn_Spacer": ["Space", "square", "a"]
}
var LIST_OF = { "directory-shortcuts": "d", "application-shortcuts": "a", "context-menu-items": "c" }

// a(ib) lists: the number is a type, the flag says whether it shows.
var POWER = ["Log out", "Lock", "Restart", "Power off", "Suspend", "Hybrid sleep", "Hibernate", "Switch user", "Firmware setup"]
var CATEGORY = ["Favorites", "Frequent apps", "All apps", "Pinned apps", "Recent files"]
function toggleName(key, n) {
    var t = key === "power-options" ? POWER : CATEGORY
    return n >= 0 && n < t.length ? t[n] : "Type " + n
}

// Dash to Panel's hover animations: one value per animation type.
var ANIMATION = { "SIMPLE": "Simple", "RIPPLE": "Ripple", "PLANK": "Plank" }
function keyName(k) {
    if (ANIMATION[k]) return ANIMATION[k]
    var s = String(k).replace(/[-_]+/g, " ").toLowerCase()
    return s.charAt(0).toUpperCase() + s.substring(1)
}

// Spawn's colour presets: the fields of one preset, in Spawn's order.
// (src/theme/css.ts ThemeColors: background, foreground, border, borderWidth, borderRadius, fontSize,
// separator, itemHoverBg, itemHoverFg, itemActiveBg, itemActiveFg)
var PRESET_FIELDS = ["Name", "Background", "Text", "Border", "Border width", "Corner radius", "Text size",
                     "Separator", "Hover", "Hover text", "Selected", "Selected text"]

// Words and limits for the editor's fields, by setting.
var FIELDS = {
    "animate-appicon-hover-animation-duration": { unit: "ms", inUseKey: "animate-appicon-hover-animation-type",
        hint: "One value for each hover animation. Dash to Panel uses the one for the animation you picked." },
    "animate-appicon-hover-animation-rotation": { unit: "°", inUseKey: "animate-appicon-hover-animation-type",
        hint: "One value for each hover animation. Dash to Panel uses the one for the animation you picked." },
    "animate-appicon-hover-animation-zoom": { unit: "×", inUseKey: "animate-appicon-hover-animation-type",
        hint: "How much the icon grows, for each hover animation. 1 is its own size." },
    "animate-appicon-hover-animation-travel": { inUseKey: "animate-appicon-hover-animation-type",
        hint: "How far the icon moves up, as a share of its size, for each hover animation." },
    "animate-appicon-hover-animation-extent": { inUseKey: "animate-appicon-hover-animation-type",
        hint: "How many neighbouring icons move with it, for each hover animation." },
    "animate-appicon-hover-animation-convexity": { inUseKey: "animate-appicon-hover-animation-type",
        hint: "How rounded the wave of moving icons is, for each hover animation." },
    "icon-size-grid": { unit: "px", empty: -1, emptyText: "Automatic",
        hint: "Leave a field empty to let Spawn size it from the grid." },
    "menu-arrow-rise": { label: "Distance", on: "Use your own distance", unit: "px", min: 0, max: 100 },
    "menu-button-border-radius": { label: "Radius", on: "Use your own radius", unit: "px", min: 0, max: 999 },
    "menu-button-border-width": { label: "Width", on: "Use your own width", unit: "px", min: 0, max: 20 },
    "search-entry-border-radius": { label: "Radius", on: "Use your own radius", unit: "px", min: 0, max: 999 }
}
