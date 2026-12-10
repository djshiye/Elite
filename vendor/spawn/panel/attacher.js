// ButtonAttacher: keeps exactly one MenuButton on every valid panel target.
//
// This is the anti-ArcMenu-bug code. Rules it implements:
//   * Never trusts a cached panel: every reconcile() asks PanelTargets for a FRESH
//     resolution, compares panel identity with what each attachment was built for, and
//     rebuilds attachments whose panel object changed or whose button is no longer healthy.
//   * attach() runs synchronously in start(); later changes arrive through the debounced
//     'changed' of PanelTargets, plus a backoff retry timer (100 ms doubling to 2 s) while
//     a panel extension is active but has no valid panel yet. After GIVE_UP_MS (10 s) it falls
//     back to Main.panel, warns once, and from then on retries only every FALLBACK_RETRY_MS (30 s)
//     besides the 'changed' triggers.
//   * Every removal is guarded (`?.`, try/catch); one failing removal never blocks the rest.
//   * Hiding the Activities button (panel/activities.ts) remembers the PREVIOUS visibility and restores
//     exactly that (on setting off, on dispose, and for panels that went away); it re-hides the button
//     when something else (ArcMenu being disabled) shows it while the setting is on.
//   * RE-KEYING: when a target's key changes but the underlying panel object is the same (e.g.
//     Dash to Panel's primary wrapper `.panel === Main.panel`, so 'main' becomes 'dtp:0'), the
//     existing attachment is moved to the new key instead of destroying and recreating the
//     button, so an open popup anchored to it survives.
//
// Public API:
//   new ButtonAttacher(scope, deps: AttacherDeps)
//   attacher.start(): void              attach now, subscribe to changes; idempotent
//   attacher.reconcile(): void          re-evaluate targets (safe to call any time)
//   attacher.buttons(): MenuButton[]    live buttons (first one is used as popup default anchor)
//   attacher.status(): AttachmentStatus Dev/diagnostics snapshot; every AttachmentInfo carries
//                                       `side` ('top'|'bottom'|'left'|'right'), the screen edge of
//                                       that attachment's panel (see also MenuButton.side/arrowSide)
//                                       and `intellihide`, the Dash to Panel intellihide state of its
//                                       panel ({enabled, hold, visible, translation}, null without DtP)
//   AttacherDeps: {settings, targets, createButton: () => MenuButton}
import GLib from 'gi://GLib';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import { STATUS_AREA_ROLE } from '../core/constants.js';
import { debounce } from '../core/debounce.js';
import { error, log, warn } from '../core/log.js';
import { ActivitiesHider } from './activities.js';
import { intellihideStatus } from './intellihide.js';
import { dtpWrapperOfPanel } from './targets.js';
import { GIVE_UP_MS, isActorAlive, panelSlot, retryDelayMs, samePanel, targetKey, validatePanel, } from './validate.js';
const REPOSITION_KEYS = ['position-in-panel', 'menu-button-position-offset', 'multi-monitor'];
const REFRESH_KEYS = [
    'menu-button-appearance', 'menu-button-text', 'menu-button-icon', 'menu-button-icon-size', 'menu-button-padding',
];
export class ButtonAttacher {
    _scope;
    _deps;
    _attachments = new Map();
    _activities = new ActivitiesHider();
    _started = false;
    _disposed = false;
    _pendingSince = null;
    /** True while the current problem episode is served by the Main.panel fallback (warn once, retry slowly). */
    _fellBack = false;
    _attempt = 0;
    _cancelRetry = null;
    _reconciling = false;
    _again = false;
    constructor(scope, deps) {
        this._scope = scope;
        this._deps = deps;
        scope.add(() => this._dispose(), 'ButtonAttacher');
    }
    start() {
        if (this._started || this._disposed)
            return;
        this._started = true;
        const { settings, targets } = this._deps;
        targets.onChanged(this._scope, () => this.reconcile());
        const rebuild = debounce(this._scope, 100, () => {
            this._removeAll();
            this.reconcile();
        });
        settings.onChanged(this._scope, REPOSITION_KEYS, () => rebuild.call());
        settings.onChanged(this._scope, REFRESH_KEYS, () => {
            for (const a of this._attachments.values())
                this._guard('refresh button', () => a.button.refresh());
        });
        settings.onChanged(this._scope, ['hide-activities-button'], () => this._applyActivities());
        targets.start();
        this.reconcile();
    }
    buttons() {
        return [...this._attachments.values()].filter(a => this._isHealthy(a)).map(a => a.button);
    }
    status() {
        return {
            attachments: [...this._attachments.values()].map(a => ({
                key: a.target.key,
                kind: a.target.kind,
                monitorIndex: a.target.monitorIndex,
                attached: this._isHealthy(a),
                fallback: a.fallback,
                side: this._sideOf(a),
                icon: this._iconOf(a),
                active: this._activeOf(a),
                intellihide: intellihideStatus(dtpWrapperOfPanel(a.target.panel)),
            })),
            pending: this._pendingSince !== null,
            pendingForMs: this._pendingSince === null ? 0 : this._now() - this._pendingSince,
        };
    }
    reconcile() {
        if (this._disposed)
            return;
        // Re-entrancy guard: a destroy signal fired while reconciling asks for another pass.
        if (this._reconciling) {
            this._again = true;
            return;
        }
        this._reconciling = true;
        try {
            do {
                this._again = false;
                this._reconcileOnce();
            } while (this._again && !this._disposed);
        }
        catch (e) {
            error('reconcile failed', e);
            this._markProblem();
            // _reconcileOnce threw before it could arm the retry; without this the button stays
            // missing until some unrelated change arrives.
            this._scheduleRetry();
        }
        finally {
            this._reconciling = false;
        }
    }
    // ---- internals ----
    _now() {
        return Math.floor(GLib.get_monotonic_time() / 1000);
    }
    _reconcileOnce() {
        const resolution = this._deps.targets.resolve();
        let desired = resolution.targets;
        let fallback = false;
        if (desired.length === 0) {
            // Nothing valid right now. Keep healthy attachments, retry with backoff, and
            // after GIVE_UP_MS fall back to Main.panel.
            this._markProblem();
            const waited = this._now() - (this._pendingSince ?? this._now());
            if (waited >= GIVE_UP_MS) {
                const main = Main.panel;
                if (validatePanel(main).ok) {
                    if (!this._fellBack)
                        warn(`no valid panel target for ${waited} ms (${resolution.reason}); falling back to the main panel`);
                    desired = [{ key: targetKey('main', 0), kind: 'main', panel: main, monitorIndex: Main.layoutManager.primaryIndex, isPrimary: true }];
                    fallback = true;
                }
            }
        }
        // 1. Remove attachments that are unhealthy, stale (panel object replaced), or no
        //    longer wanted. When nothing is desired yet we keep what still works.
        if (desired.length > 0) {
            const keep = new Set();
            const claimed = new Set();
            for (const a of [...this._attachments.values()]) {
                const want = desired.find(t => t.key === a.target.key);
                if (want && samePanel(want, a.target) && this._isHealthy(a)) {
                    a.target = want;
                    a.fallback = fallback;
                    keep.add(a);
                    claimed.add(want.key);
                }
            }
            // Same panel object under a different key: move the attachment, keep the button.
            for (const a of [...this._attachments.values()]) {
                if (keep.has(a) || !this._isHealthy(a))
                    continue;
                const want = desired.find(t => !claimed.has(t.key) && samePanel(t, a.target));
                if (!want)
                    continue;
                this._rekey(a, want, fallback);
                keep.add(a);
                claimed.add(want.key);
            }
            for (const a of [...this._attachments.values()]) {
                if (!keep.has(a))
                    this._remove(a);
            }
        }
        else {
            for (const a of [...this._attachments.values()]) {
                if (!this._isHealthy(a))
                    this._remove(a);
            }
        }
        // 2. Attach what is missing.
        for (const target of desired) {
            if (this._attachments.has(target.key))
                continue;
            try {
                this._attach(target, fallback);
            }
            catch (e) {
                error(`attach to ${target.key} failed`, e);
                this._markProblem();
            }
        }
        // Cleared only once everything is attached, so failing passes keep their growing backoff.
        // Fallback attachments keep retrying the real targets in the background.
        if (desired.length > 0 && !fallback && desired.every(t => this._attachments.has(t.key)))
            this._clearProblem();
        else if (this._pendingSince !== null)
            this._fellBack = fallback;
        // 3. Activities button (all current panels plus the shell's own).
        this._applyActivities(desired.map(t => t.panel));
        if (this._pendingSince !== null)
            this._scheduleRetry();
    }
    _attach(target, fallback) {
        const panel = target.panel;
        const stale = panel.statusArea?.[STATUS_AREA_ROLE];
        if (stale) {
            // A previous instance of ours that outlived its owner (or a failed removal).
            this._guard('destroy stale button', () => stale.destroy?.());
            this._guard('clear stale statusArea entry', () => {
                if (panel.statusArea?.[STATUS_AREA_ROLE] === stale)
                    delete panel.statusArea[STATUS_AREA_ROLE];
            });
        }
        const { settings } = this._deps;
        const counts = {
            left: panel._leftBox?.get_n_children?.() ?? 0,
            center: panel._centerBox?.get_n_children?.() ?? 0,
            right: panel._rightBox?.get_n_children?.() ?? 0,
        };
        const slot = panelSlot(settings.get('position-in-panel'), settings.get('menu-button-position-offset'), counts);
        const button = this._deps.createButton();
        const scope = this._scope.child(`attachment ${target.key}`);
        const attachment = { target, button, scope, fallback, removing: false };
        try {
            panel.addToStatusArea?.(STATUS_AREA_ROLE, button, slot.index, slot.box);
        }
        catch (e) {
            this._guard('destroy button after failed add', () => button.destroy());
            scope.dispose();
            throw e;
        }
        // If the panel (or its extension) destroys the button behind our back, re-evaluate.
        scope.connect(button, 'destroy', () => {
            if (attachment.removing)
                return;
            attachment.removing = true;
            if (this._attachments.get(attachment.target.key) === attachment)
                this._attachments.delete(attachment.target.key);
            attachment.scope.dispose();
            if (!this._disposed)
                this._deps.targets.notifyChanged();
        });
        this._attachments.set(target.key, attachment);
        log(`attached to ${target.key}${fallback ? ' (fallback)' : ''}`);
    }
    _rekey(a, target, fallback) {
        const old = a.target.key;
        if (this._attachments.get(old) === a)
            this._attachments.delete(old);
        a.target = target;
        a.fallback = fallback;
        this._attachments.set(target.key, a);
        log(`re-keyed attachment ${old} -> ${target.key} (same panel, button kept)`);
    }
    _iconOf(a) {
        try {
            return a.button.iconDebug();
        }
        catch {
            return null;
        }
    }
    _activeOf(a) {
        try {
            return a.button.has_style_pseudo_class('active');
        }
        catch {
            return false;
        }
    }
    _sideOf(a) {
        try {
            return a.button.side;
        }
        catch {
            return 'top';
        }
    }
    _remove(a) {
        a.removing = true;
        if (this._attachments.get(a.target.key) === a)
            this._attachments.delete(a.target.key);
        a.scope.dispose();
        this._guard(`destroy button ${a.target.key}`, () => {
            if (isActorAlive(a.button))
                a.button.destroy();
        });
        this._guard(`clear statusArea ${a.target.key}`, () => {
            const area = a.target.panel?.statusArea;
            if (area && area[STATUS_AREA_ROLE] === a.button)
                delete area[STATUS_AREA_ROLE];
        });
    }
    _removeAll() {
        for (const a of [...this._attachments.values()])
            this._remove(a);
    }
    _isHealthy(a) {
        try {
            if (a.removing)
                return false;
            const actor = a.button;
            if (!isActorAlive(actor))
                return false;
            if (!validatePanel(a.target.panel).ok)
                return false;
            return a.target.panel.statusArea?.[STATUS_AREA_ROLE] === a.button;
        }
        catch {
            return false;
        }
    }
    _applyActivities(extraPanels = []) {
        this._guard('activities button', () => {
            const hide = this._deps.settings.get('hide-activities-button');
            const panels = [Main.panel];
            for (const a of this._attachments.values())
                panels.push(a.target.panel);
            panels.push(...extraPanels);
            this._activities.apply(hide, panels);
        });
    }
    _markProblem() {
        if (this._pendingSince === null) {
            this._pendingSince = this._now();
            this._attempt = 0;
        }
    }
    _clearProblem() {
        if (this._fellBack)
            log('valid panel targets again; leaving the main-panel fallback');
        this._fellBack = false;
        this._pendingSince = null;
        this._attempt = 0;
        this._cancelRetry?.();
        this._cancelRetry = null;
    }
    _scheduleRetry() {
        if (this._cancelRetry || this._disposed)
            return;
        const delay = retryDelayMs(this._attempt++, this._fellBack);
        this._cancelRetry = this._scope.timeout(delay, () => {
            this._cancelRetry = null;
            this.reconcile();
        });
    }
    _guard(what, fn) {
        try {
            fn();
        }
        catch (e) {
            warn(`${what} failed`, e);
        }
    }
    _dispose() {
        if (this._disposed)
            return;
        this._disposed = true;
        this._cancelRetry = null;
        this._removeAll();
        this._guard('restore Activities button', () => this._activities.restore());
    }
}
