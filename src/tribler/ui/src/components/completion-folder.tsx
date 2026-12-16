import {useEffect, useId, useRef, useState} from "react";
import toast from "react-hot-toast";
import {useTranslation} from "react-i18next";
import {EDIT_DELAY_MS} from "@/pages/Settings/autosave";
import {triblerService} from "@/services/tribler.service";
import {changeCompletion, completionDefaults, completionState} from "./completion";
import {PathInput} from "./path-input";
import {Checkbox} from "./ui/checkbox";
import {Label} from "./ui/label";
import type {CompletionDefaults, CompletionFolderProps, CompletionState} from "./types";

export function CompletionFolder({defaults, onDownloadPath}: CompletionFolderProps) {
    const {t} = useTranslation();
    const id = useId();
    const [state, setState] = useState(() => completionState(defaults));
    const {enabled, path, byDefault, remember} = state;
    const confirmed = useRef(defaults);
    const lastSave = useRef<Promise<void>>(undefined);
    const pending = useRef<{timer: number; save: () => void}>(undefined);
    const dialog = !!onDownloadPath;

    function flush() {
        const edit = pending.current;

        if (edit) {
            clearTimeout(edit.timer);
            pending.current = undefined;
            edit.save();
        }
    }

    useEffect(() => {
        function saved(event: Event) {
            const {detail} = event as CustomEvent<CompletionDefaults>;
            confirmed.current = detail;

            if (!dialog && !lastSave.current && !pending.current) {
                setState(completionState(detail));
            }
        }

        triblerService.completionChanges.addEventListener("saved", saved);
        window.addEventListener("pagehide", flush);
        return () => {
            flush();
            window.removeEventListener("pagehide", flush);
            triblerService.completionChanges.removeEventListener("saved", saved);
        };
    }, [dialog]);

    async function persist(defaults: CompletionDefaults) {
        const save = triblerService.saveCompletion(defaults);
        lastSave.current = save;

        try {
            await save;
        } catch {
            if (lastSave.current === save && !pending.current) {
                toast.error(t("SettingsSaveFailed"));
                const stored = completionState(confirmed.current);
                setState((current) => (dialog ? {...stored, enabled: current.enabled, path: current.path} : stored));
            }
        } finally {
            if (lastSave.current === save) {
                lastSave.current = undefined;
            }
        }
    }

    function update(change: Partial<CompletionState>, typing = false) {
        const next = changeCompletion({state, change});
        setState(next);
        const path = next.path.trim() ? next.path : undefined;
        onDownloadPath?.(next.enabled ? path : "");

        const before = completionDefaults(state);
        const after = completionDefaults(next);

        if (
            before.completed_dir === after.completed_dir &&
            before.remembered_completed_dir === after.remembered_completed_dir
        ) {
            return;
        }

        clearTimeout(pending.current?.timer);
        pending.current = undefined;

        if (typing) {
            pending.current = {timer: window.setTimeout(flush, EDIT_DELAY_MS), save: () => persist(after)};
            return;
        }

        void persist(after);
    }

    return (
        <div className="space-y-1" onBlur={flush}>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                <div className="flex items-center gap-2 sm:min-w-48">
                    <Checkbox
                        id={id}
                        checked={enabled}
                        aria-expanded={enabled}
                        onCheckedChange={(value) => {
                            const checked = value === true;
                            update(
                                dialog ? {enabled: checked} : {enabled: checked, byDefault: checked, remember: true}
                            );
                        }}
                    />
                    <Label htmlFor={id} className="cursor-pointer leading-snug">
                        {t("MoveAfterCompletion")}
                    </Label>
                </div>
                <PathInput
                    label={t("CompletionFolder")}
                    disabled={!enabled}
                    path={path}
                    onPathChange={(value) => update({path: value})}
                    onPathEdit={(value) => update({path: value}, true)}
                />
            </div>
            {enabled && !path.trim() && (
                <p className="pl-6 text-sm text-muted-foreground" role="status">
                    {t("PleaseSelectDirectory")}
                </p>
            )}
            {enabled && dialog && (
                <div className="flex flex-wrap gap-x-6 pl-6">
                    <div className="flex items-center gap-2">
                        <Checkbox
                            id={id + "-remember"}
                            checked={remember}
                            onCheckedChange={(value) => update({remember: value === true})}
                        />
                        <Label htmlFor={id + "-remember"} className="cursor-pointer py-3">
                            {t("RememberCompletionFolder")}
                        </Label>
                    </div>
                    <div className="flex items-center gap-2">
                        <Checkbox
                            id={id + "-default"}
                            checked={byDefault}
                            onCheckedChange={(value) => update({byDefault: value === true})}
                        />
                        <Label htmlFor={id + "-default"} className="cursor-pointer py-3">
                            {t("MoveByDefault")}
                        </Label>
                    </div>
                </div>
            )}
        </div>
    );
}
