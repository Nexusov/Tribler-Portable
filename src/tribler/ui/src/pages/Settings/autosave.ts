import type {Settings} from "@/models/settings.model";
import type {AutosaveOptions} from "./types";

export const EDIT_DELAY_MS = 400;

function isSection(value: unknown): value is Record<string, unknown> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

// The API merges nested keys, but replaces arrays. Never post stale settings from another panel.
function changes(previous: object, next: object): Record<string, unknown> {
    const patch: Record<string, unknown> = {};

    for (const [key, value] of Object.entries(next)) {
        const before = Reflect.get(previous, key);

        if (value === before) {
            continue;
        }

        if (isSection(value) && isSection(before)) {
            const nested = changes(before, value);

            if (Object.keys(nested).length) {
                patch[key] = nested;
            }
        } else {
            patch[key] = value;
        }
    }

    return patch;
}

export function createAutosave({initial, persist, failed, valid}: AutosaveOptions) {
    let saved = initial;
    let latest = initial;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let pending = Promise.resolve();

    function change(next: Settings) {
        clearTimeout(timer);
        timer = undefined;
        latest = next;
        pending = pending.then(async () => {
            const patch = changes(saved, next);

            if (!Object.keys(patch).length) {
                return;
            }

            try {
                await persist(patch, next);
                saved = next;
            } catch (error) {
                if (latest === next) {
                    failed(error, saved);
                }
            }
        });
    }

    function edit(next: Settings) {
        clearTimeout(timer);
        latest = next;
        // Keep an incomplete address editable. On blur, flush runs validation with feedback.
        timer = setTimeout(() => {
            if (valid(changes(saved, next), next)) {
                change(next);
            }
        }, EDIT_DELAY_MS);
    }

    function flush() {
        if (timer !== undefined) {
            change(latest);
        }

        return pending;
    }

    return {change, edit, flush};
}
