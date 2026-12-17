const gap = 12;
let active = false;
const saved = new Map();
const floating = new Set();

function desktopOf(output) {
    return workspace.currentDesktopForScreen(output);
}

function eligible(window, output, desktop) {
    return window.output === output && window.normalWindow && window.resizeable
        && !window.specialWindow && !window.transient && !window.minimized
        && !window.fullScreen && !window.maximizeMode && !window.keepAbove && !window.skipTaskbar && !window.onAllDesktops
        && window.desktops.some(item => item.id === desktop.id)
        && !floating.has(String(window.internalId));
}

function restore(window) {
    const key = String(window.internalId);
    const prior = saved.get(key);
    if (!prior)
        return;
    window.frameGeometry = prior;
    saved.delete(key);
}

function cell(window, x, y, width, height) {
    const key = String(window.internalId);
    if (!saved.has(key)) {
        const {x, y, width, height} = window.frameGeometry;
        saved.set(key, {x, y, width, height});
    }
    window.frameGeometry = {x: Math.round(x), y: Math.round(y),
                            width: Math.round(width), height: Math.round(height)};
}

function reflow() {
    if (!active)
        return;
    const output = workspace.activeScreen;
    const desktop = desktopOf(output);
    if (!output || !desktop)
        return;
    const windows = workspace.windowList().filter(window => eligible(window, output, desktop));
    // Keep the last positions as long as the window remains in this layout.
    windows.sort((a, b) => String(a.internalId).localeCompare(String(b.internalId)));
    const area = workspace.clientArea(KWin.MaximizeArea, output, desktop);
    const x = area.x + gap;
    const y = area.y + gap;
    const width = area.width - 2 * gap;
    const height = area.height - 2 * gap;
    if (windows.length === 1) {
        const w = Math.min(Math.round(width * .80), 1440);
        cell(windows[0], x + (width-w)/2, y, w, height);
        return;
    }
    const columns = windows.length === 2 ? 2 : Math.min(3, Math.ceil(Math.sqrt(windows.length)));
    const count = Math.min(windows.length, 6);
    const rows = Math.ceil(count / columns);
    for (let index=0; index<count; index++) {
        const col=index % columns;
        const row=Math.floor(index / columns);
        const cw=(width-(columns-1)*gap)/columns;
        const rh=(height-(rows-1)*gap)/rows;
        cell(windows[index], x+col*(cw+gap), y+row*(rh+gap), cw, rh);
    }
    for (const extra of windows.slice(count))
        restore(extra);
}

function track(window) {
    window.minimizedChanged.connect(reflow);
    window.readyForPaintingChanged.connect(reflow);
    window.desktopsChanged.connect(reflow);
    reflow();
}

function setMode(enabled, notify) {
    if (active === enabled)
        return;
    active = enabled;
    if (active)
        reflow();
    else {
        workspace.windowList().forEach(restore);
        floating.clear();
    }
    if (!notify)
        return;
    callDBus("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
             "Notify", "Niebla", 0, "view-split-left-right", active ? "Mosaico activado" : "Ventanas flotantes",
             active ? "Solo se distribuyen ventanas normales del escritorio actual." : "Se recuperaron las posiciones guardadas.",
             [], {}, 2600);
}

registerShortcut("NieblaAutoToggle", "Niebla: alternar mosaico", "Meta+Alt+T", () => setMode(!active, true));
registerShortcut("NieblaAutoEnable", "Niebla: activar mosaico", "", () => setMode(true, false));
registerShortcut("NieblaAutoDisable", "Niebla: desactivar mosaico", "", () => setMode(false, false));
registerShortcut("NieblaAutoFloat", "Niebla: hacer flotante la ventana activa", "Meta+Alt+F", () => {
    const window = workspace.activeWindow;
    if (!active || !window)
        return;
    const key = String(window.internalId);
    if (floating.has(key))
        floating.delete(key);
    else {
        floating.add(key);
        restore(window);
    }
    reflow();
});
registerShortcut("NieblaAutoReflow", "Niebla: redistribuir escritorio", "Meta+Alt+R", reflow);
workspace.windowAdded.connect(track);
workspace.windowRemoved.connect(window => {
    const key = String(window.internalId);
    saved.delete(key);
    floating.delete(key);
    reflow();
});
workspace.currentDesktopChanged.connect(reflow);
workspace.windowList().forEach(track);

setMode(readConfig("StartTiled", false), false);
