import type {DownloadFocusOptions} from "./types";

const MARKER_LIFETIME_MS = 4000;

export function isTabActive(): boolean {
    return !document.hidden && document.hasFocus();
}

export function requestDownloadFocus({label, marker}: DownloadFocusOptions): (() => void) | undefined {
    if (!isTabActive()) {
        try {
            window.focus();
        } catch {
            // The browser may reject focus even for a visible tab.
        }
    }

    if (isTabActive()) {
        return;
    }

    // Browsers can silently ignore focus requests from background tabs.
    const original = document.title;
    const fallback = `${label} · Tribler`;
    const showFallback = () => {
        document.title = fallback;
    };
    const timer = marker ? setTimeout(showFallback, MARKER_LIFETIME_MS) : undefined;
    document.title = marker ? `${fallback} [${marker}]` : fallback;

    const restore = () => {
        clearTimeout(timer);
        document.title = original;
        window.removeEventListener("focus", restore);
        document.removeEventListener("visibilitychange", onVisibilityChange);
    };
    const onVisibilityChange = () => {
        if (!document.hidden) {
            restore();
        }
    };

    window.addEventListener("focus", restore);
    document.addEventListener("visibilitychange", onVisibilityChange);
    return restore;
}
