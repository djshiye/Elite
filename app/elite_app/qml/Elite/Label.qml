import QtQuick

// Text in Elite's type ramp (QuietLabel), read by a screen reader as static text.
QuietLabel {
    Accessible.role: Accessible.StaticText
    Accessible.name: text
}
