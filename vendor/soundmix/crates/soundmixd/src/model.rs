//! Backend-independent data model and the pure logic around it.
//!
//! Everything here is free of I/O so it can be unit tested exhaustively.

use std::fmt;

/// Highest volume a client may request (150 %, same ceiling as GNOME's
/// "over-amplification").
pub const VOLUME_MAX: f64 = 1.5;

/// Raw protocol value that means 100 %.
pub const RAW_NORM: u32 = 0x1_0000;

/// Identifier used for the default output in `Levels` signals.
pub const OUTPUT_LEVEL_ID: u32 = 0;

/// Longest string we accept from, or pass on to, a peer.
pub const MAX_TEXT_LEN: usize = 256;

/// One application stream, as exposed over D-Bus.
#[derive(Debug, Clone, PartialEq)]
pub struct StreamInfo {
    /// Opaque, non-zero, stable for the life of the stream.
    pub id: u32,
    /// Stable grouping key: every stream of one application shares it.
    pub app_key: String,
    pub app_name: String,
    /// Desktop-file id without `.desktop`; may be empty.
    pub app_id: String,
    pub icon_name: String,
    pub title: String,
    /// Perceptual volume, `0.0..=1.5`, `1.0` is 100 %.
    pub volume: f64,
    pub muted: bool,
    /// Audio is flowing right now (not paused / corked).
    pub active: bool,
    /// 0 when unknown.
    pub pid: u32,
}

/// One output device (sink).
#[derive(Debug, Clone, PartialEq)]
pub struct OutputInfo {
    pub name: String,
    pub description: String,
    pub icon_name: String,
    pub volume: f64,
    pub muted: bool,
    pub is_default: bool,
}

/// Why a requested volume was refused.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct InvalidVolume;

impl fmt::Display for InvalidVolume {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("volume must be a finite number")
    }
}

/// Validates a client-supplied volume: NaN and infinities are refused, finite
/// values are clamped into `0.0..=VOLUME_MAX`.
pub fn sanitize_volume(volume: f64) -> Result<f64, InvalidVolume> {
    if volume.is_finite() {
        Ok(volume.clamp(0.0, VOLUME_MAX))
    } else {
        Err(InvalidVolume)
    }
}

/// Converts raw per-channel volumes to the single perceptual value shown in a
/// UI. Like GNOME, the loudest channel wins.
#[must_use]
pub fn ui_volume(raw: &[u32]) -> f64 {
    let max = raw.iter().copied().max().unwrap_or(0);
    f64::from(max) / f64::from(RAW_NORM)
}

/// Scales raw per-channel volumes so that the loudest channel lands on
/// `target`, keeping the left/right balance intact. `target` must already be
/// sanitized.
#[must_use]
pub fn scale_raw(raw: &[u32], target: f64) -> Vec<u32> {
    let target_raw = to_raw(target);
    let max = raw.iter().copied().max().unwrap_or(0);
    if max == 0 {
        return vec![target_raw; raw.len().max(1)];
    }
    raw.iter()
        .map(|&ch| {
            let scaled = u64::from(ch) * u64::from(target_raw) / u64::from(max);
            u32::try_from(scaled).unwrap_or(u32::MAX)
        })
        .collect()
}

fn to_raw(volume: f64) -> u32 {
    let clamped = volume.clamp(0.0, VOLUME_MAX);
    // In range by construction: 0.0..=1.5 times 65536.
    #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
    let raw = (clamped * f64::from(RAW_NORM)).round() as u32;
    raw
}

/// Removes control characters and caps the length of text that came from
/// another process before it is forwarded to clients.
#[must_use]
pub fn clean_text(input: &str) -> String {
    input
        .chars()
        .filter(|c| !c.is_control())
        .take(MAX_TEXT_LEN)
        .collect::<String>()
        .trim()
        .to_owned()
}

/// Raw identity hints a stream carries about its application.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct AppHints {
    pub app_id: String,
    pub app_name: String,
    pub icon_name: String,
    pub binary: String,
}

/// What a matching desktop entry contributes to an identity.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct DesktopMatch {
    pub id: String,
    pub name: String,
    pub icon: String,
}

/// The resolved identity shown to the user.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppIdentity {
    pub app_key: String,
    pub app_name: String,
    pub app_id: String,
    pub icon_name: String,
}

pub const FALLBACK_ICON: &str = "audio-x-generic";

/// Icons are always themed names. A path could point anywhere on disk.
fn themed(name: &str) -> &str {
    if name.contains('/') { "" } else { name }
}

/// Combines what the stream says about itself with the matching desktop entry
/// (if any) into the identity shown to the user.
#[must_use]
pub fn resolve_identity(hints: &AppHints, entry: Option<&DesktopMatch>, index: u32) -> AppIdentity {
    let app_id = entry
        .map(|e| e.id.clone())
        .filter(|id| !id.is_empty())
        .unwrap_or_else(|| hints.app_id.clone());

    // Many apps report their binary name ("spotify", "mpv") as their name;
    // the desktop entry has the proper, translated one.
    let app_name = match entry {
        Some(e) if looks_like_a_binary(&hints.app_name, &hints.binary) && !e.name.is_empty() => {
            e.name.clone()
        }
        _ => first_non_empty(&[&hints.app_name, &hints.binary, "Unknown app"]),
    };

    // Always a themed icon name, never a file path.
    let icon_name = first_non_empty(&[
        themed(&hints.icon_name),
        entry.map_or("", |e| themed(&e.icon)),
        themed(&app_id),
        themed(&hints.binary),
        FALLBACK_ICON,
    ]);

    let key_source = first_non_empty(&[&app_id, &hints.binary, &hints.app_name]);
    let app_key = if key_source.is_empty() {
        format!("stream-{index}")
    } else {
        key_source.to_lowercase()
    };

    AppIdentity {
        app_key,
        app_name,
        app_id,
        icon_name,
    }
}

/// True for names such as `spotify` or `pw-cat`: empty, identical to the
/// program name, or made only of lower-case ASCII, digits and separators.
/// Names in scripts without letter case (Chinese, Arabic, ...) are never
/// treated as binary names.
fn looks_like_a_binary(name: &str, binary: &str) -> bool {
    name.is_empty()
        || name == binary
        || name
            .chars()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || matches!(c, '-' | '_' | '.'))
}

fn first_non_empty(candidates: &[&str]) -> String {
    candidates
        .iter()
        .find(|c| !c.is_empty())
        .map(|c| (*c).to_owned())
        .unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sanitize_rejects_non_finite() {
        assert_eq!(sanitize_volume(f64::NAN), Err(InvalidVolume));
        assert_eq!(sanitize_volume(f64::INFINITY), Err(InvalidVolume));
        assert_eq!(sanitize_volume(f64::NEG_INFINITY), Err(InvalidVolume));
    }

    #[test]
    fn sanitize_clamps_finite() {
        assert_eq!(sanitize_volume(-3.0), Ok(0.0));
        assert_eq!(sanitize_volume(0.42), Ok(0.42));
        assert_eq!(sanitize_volume(1e300), Ok(VOLUME_MAX));
    }

    #[test]
    fn ui_volume_uses_loudest_channel() {
        assert!((ui_volume(&[RAW_NORM / 2, RAW_NORM]) - 1.0).abs() < 1e-9);
        assert!(ui_volume(&[]).abs() < 1e-9);
    }

    #[test]
    fn scale_keeps_balance() {
        let scaled = scale_raw(&[RAW_NORM, RAW_NORM / 2], 0.5);
        assert_eq!(scaled, vec![RAW_NORM / 2, RAW_NORM / 4]);
    }

    #[test]
    fn scale_from_silence_sets_every_channel() {
        assert_eq!(scale_raw(&[0, 0], 1.0), vec![RAW_NORM, RAW_NORM]);
        assert_eq!(scale_raw(&[], 1.0), vec![RAW_NORM]);
    }

    #[test]
    fn scale_round_trips_through_ui_volume() {
        for step in 0..=150 {
            let target = f64::from(step) / 100.0;
            let scaled = scale_raw(&[40_000, 20_000], target);
            assert!((ui_volume(&scaled) - target).abs() < 1e-4, "step {step}");
        }
    }

    #[test]
    fn scale_never_exceeds_ceiling() {
        let scaled = scale_raw(&[u32::MAX, 1], VOLUME_MAX);
        assert!(scaled.iter().all(|&v| v <= to_raw(VOLUME_MAX)));
    }

    #[test]
    fn clean_text_strips_controls_and_caps_length() {
        assert_eq!(clean_text(" a\u{0}b\n\u{1b}[31mc "), "ab[31mc");
        assert_eq!(clean_text(&"x".repeat(10_000)).len(), MAX_TEXT_LEN);
    }

    fn hints(id: &str, name: &str, icon: &str, binary: &str) -> AppHints {
        AppHints {
            app_id: id.into(),
            app_name: name.into(),
            icon_name: icon.into(),
            binary: binary.into(),
        }
    }

    #[test]
    fn identity_prefers_desktop_entry_for_poor_names() {
        let entry = DesktopMatch {
            id: "com.spotify.Client".into(),
            name: "Spotify".into(),
            icon: "com.spotify.Client".into(),
        };
        let id = resolve_identity(&hints("", "spotify", "", "spotify"), Some(&entry), 7);
        assert_eq!(id.app_name, "Spotify");
        assert_eq!(id.app_id, "com.spotify.Client");
        assert_eq!(id.icon_name, "com.spotify.Client");
        assert_eq!(id.app_key, "com.spotify.client");
    }

    #[test]
    fn identity_keeps_good_names() {
        let entry = DesktopMatch {
            id: "firefox".into(),
            name: "Firefox Web Browser".into(),
            icon: "firefox".into(),
        };
        let id = resolve_identity(&hints("", "Firefox", "firefox", "firefox"), Some(&entry), 7);
        assert_eq!(id.app_name, "Firefox");
        assert_eq!(id.app_key, "firefox");
    }

    #[test]
    fn names_in_any_script_are_respected() {
        let entry = DesktopMatch {
            id: "com.tencent.WeChat".into(),
            name: "WeChat".into(),
            icon: String::new(),
        };
        for name in ["微信", "تلغرام", "Wechat", "VLC media player"] {
            let id = resolve_identity(&hints("", name, "", "wechat"), Some(&entry), 1);
            assert_eq!(id.app_name, name);
        }
        for name in ["", "wechat", "pw-cat", "mpv"] {
            let id = resolve_identity(&hints("", name, "", "wechat"), Some(&entry), 1);
            assert_eq!(id.app_name, "WeChat", "{name:?}");
        }
    }

    #[test]
    fn icon_is_never_a_path() {
        let id = resolve_identity(&hints("", "App", "/opt/app/icon.png", "app"), None, 1);
        assert_eq!(id.icon_name, "app");
    }

    #[test]
    fn identity_without_any_hint_is_still_usable() {
        let id = resolve_identity(&AppHints::default(), None, 42);
        assert_eq!(id.app_key, "stream-42");
        assert_eq!(id.app_name, "Unknown app");
        assert_eq!(id.icon_name, FALLBACK_ICON);
        assert_eq!(id.app_id, "");
    }
}
