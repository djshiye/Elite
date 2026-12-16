// SPDX-License-Identifier: Apache-2.0
// Colours and sizes shared by every part of the mixer window. The palette
// mirrors GNOME's (Adwaita) so the window and the top-bar popup feel like one
// product. Follows the system light/dark preference.
import QtQuick

QtObject {
    id: theme

    // "" follows the system; "light" / "dark" force a scheme (used by previews).
    property string forceScheme: ""
    // Follows the desktop's "high contrast" setting where Qt reports it
    // (Qt 6.10 and newer); 1 is Qt.ContrastPreference.HighContrast.
    property bool highContrast: (Qt.styleHints.accessibility?.contrastPreference ?? 0) === 1

    readonly property SystemPalette _palette: SystemPalette {}
    readonly property bool dark: {
        if (forceScheme !== "")
            return forceScheme === "dark";
        // Qt ≥ 6.5 knows the desktop's preference; older Qt infers it.
        if (Qt.styleHints.colorScheme !== undefined && Qt.styleHints.colorScheme !== 0)
            return Qt.styleHints.colorScheme === 2;
        return _palette.window.hslLightness < 0.5;
    }

    readonly property color window: dark ? "#1d1d20" : "#f6f5f4"
    readonly property color card: dark ? "#2a2a2e" : "#ffffff"
    readonly property color cardHover: dark ? "#323237" : "#fbfbfb"
    readonly property color outputCard: dark ? "#25303f" : "#e8f0fb"
    readonly property color border: highContrast ? text : (dark ? "#0dffffff" : "#14000000")
    readonly property color text: dark ? "#ffffff" : "#1e1e1e"
    readonly property color dim: highContrast ? text : (dark ? "#a0a0a8" : "#64646a")
    readonly property color track: dark ? "#45454d" : "#dcdbd8"
    readonly property color accent: dark ? "#3584e4" : "#1c71d8"
    readonly property color mutedFill: dark ? "#6b6b74" : "#b4b3b0"
    readonly property color handle: "#ffffff"
    readonly property color danger: dark ? "#ff7b63" : "#c01c28"

    readonly property color meterLow: "#33d17a"
    readonly property color meterMid: "#f6d32d"
    readonly property color meterHigh: "#e01b24"

    readonly property int radius: 18
    readonly property int stripWidth: 124
    readonly property int quick: 120   // ms, small state changes
    readonly property int smooth: 220  // ms, things entering and leaving

    readonly property string fontFamily: Qt.application.font.family
}
