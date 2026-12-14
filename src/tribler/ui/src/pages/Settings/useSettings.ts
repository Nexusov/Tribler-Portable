import {useEffect, useRef, useState} from "react";
import {t} from "i18next";
import toast from "react-hot-toast";
import type {Settings} from "@/models/settings.model";
import {triblerService} from "@/services/tribler.service";
import {isErrorDict} from "@/services/reporting";
import {createAutosave} from "./autosave";
import type {SettingsEditor} from "./types";
import {validBindings} from "./bindings";

let previousPage = Promise.resolve();

async function persist(patch: Partial<Settings>, next: Settings) {
    if (!validBindings(patch, next)) {
        throw new Error(t("InvalidBinding", "Check addresses and ports."));
    }

    const result = await triblerService.setSettings(patch);

    if (result !== true) {
        throw new Error(isErrorDict(result) ? result.error.message : t("ToastErrorGenNetworkErr"));
    }

    if (patch.rss?.urls) {
        const response = await triblerService.updateRSS(patch.rss.urls).catch(() => undefined);

        if (!response || isErrorDict(response) || !response.modified) {
            toast.error(t("RSSRefreshFailed", "Feeds saved. Restart Tribler to refresh them."));
        }
    }

    if (patch.ui?.dev_mode !== undefined) {
        window.location.reload();
    }
}

export function useSettings(): SettingsEditor {
    const [settings, display] = useState<Settings>();
    const queue = useRef<ReturnType<typeof createAutosave>>(undefined);

    function flush() {
        queue.current?.flush();
    }

    useEffect(() => {
        let cancelled = false;

        async function load() {
            await previousPage;

            if (cancelled) {
                return;
            }

            const initial = await triblerService.getSettings();

            if (cancelled) {
                return;
            }

            if (!initial || isErrorDict(initial)) {
                toast.error(`${t("ToastErrorGetSettings")} ${initial?.error.message ?? t("ToastErrorGenNetworkErr")}`);
                return;
            }

            display(initial);
            queue.current = createAutosave({
                initial,
                valid: validBindings,
                persist,
                failed(error, previous) {
                    const message = error instanceof Error ? error.message : t("ToastErrorGenNetworkErr");
                    toast.error(`${t("SettingsSaveFailed", "Could not save settings")}. ${message}`, {
                        id: "save-error",
                    });

                    if (!cancelled) {
                        display(previous);
                    }
                },
            });
        }

        load().catch(() => {
            if (!cancelled) {
                toast.error(t("ToastErrorGetSettings"));
            }
        });
        window.addEventListener("pagehide", flush);

        return () => {
            cancelled = true;
            window.removeEventListener("pagehide", flush);

            if (queue.current) {
                previousPage = queue.current.flush();
            }
        };
    }, []);

    function setSettings(next: Settings) {
        display(next);
        queue.current?.change(next);
    }

    function editSettings(next: Settings) {
        display(next);
        queue.current?.edit(next);
    }

    return {settings, setSettings, editSettings, flush};
}
