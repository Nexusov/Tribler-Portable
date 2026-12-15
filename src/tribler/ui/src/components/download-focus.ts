export function isTabActive(): boolean {
    return !document.hidden && document.hasFocus();
}

export function requestDownloadFocus(label: string): (() => void) | undefined {
    if (!isTabActive()) {
        window.focus();
    }

    if (isTabActive()) {
        return;
    }

    // Browsers can silently ignore focus requests from background tabs.
    const original = document.title;
    document.title = `${label} · Tribler`;

    const restore = () => {
        document.title = original;
        window.removeEventListener("focus", restore);
    };

    window.addEventListener("focus", restore);
    return restore;
}
