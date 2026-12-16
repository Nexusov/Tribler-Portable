import type {CompletionChange, CompletionDefaults, CompletionState} from "./types";

export function completionState(defaults: CompletionDefaults): CompletionState {
    const path = defaults.completed_dir || defaults.remembered_completed_dir || "";
    const enabled = !!defaults.completed_dir;
    return {path, enabled, remember: !!path, byDefault: enabled};
}

export function changeCompletion({state, change}: CompletionChange): CompletionState {
    const next = {...state, ...change};

    if (change.byDefault) {
        next.remember = true;
    }

    if (change.remember === false) {
        next.byDefault = false;
    }

    return next;
}

export function completionDefaults({path, remember, byDefault}: CompletionState): CompletionDefaults {
    // Only completed_dir is applied to downloads that bypass the dialog.
    const folder = remember && path.trim() ? path : "";
    return {completed_dir: byDefault ? folder : "", remembered_completed_dir: byDefault ? "" : folder};
}
