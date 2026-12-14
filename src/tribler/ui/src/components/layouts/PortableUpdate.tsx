import {useEffect, useState} from "react";
import {useTranslation} from "react-i18next";
import {UpdateIcon} from "@radix-ui/react-icons";
import {triblerService} from "@/services/tribler.service";
import {Button} from "../ui/button";
import {
    Dialog,
    DialogClose,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    DialogTrigger,
} from "../ui/dialog";
import type {PortableUpdateProps} from "./types";
import {downloadPercent, watchUpdate} from "./watchUpdate";

export function PortableUpdate({update, onChange}: PortableUpdateProps) {
    const {t} = useTranslation();
    const [submitting, setSubmitting] = useState(false);
    const {state, version, error} = update;
    const pending = state === "checking" || state === "downloading";

    useEffect(() => {
        if (pending) {
            return watchUpdate({read: (signal) => triblerService.getPortableUpdate(signal), report: onChange, version});
        }
    }, [pending, onChange, version]);

    if (state === "checking" || state === "current" || state === "restarting") {
        return null;
    }

    async function submit() {
        if (error === "local") {
            onChange({state: "checking", version: null});
            return;
        }

        setSubmitting(true);
        try {
            onChange(await triblerService.requestPortableUpdate(version));
        } catch {
            onChange({state: "error", version, error: "local"});
        } finally {
            setSubmitting(false);
        }
    }

    const issue = t(`PortableUpdateIssue.${error ?? "unknown"}`);

    if (!version || error === "local") {
        return (
            <div className="mt-auto py-2">
                <p role="status" className="mb-2 text-xs text-muted-foreground">
                    {issue}
                </p>
                <Button variant="outline" size="sm" className="w-full" disabled={submitting} onClick={submit}>
                    {t("PortableRetry")}
                </Button>
            </div>
        );
    }

    const action = t(pending ? "PortableUpdating" : "PortableUpdate");
    const percent = pending ? downloadPercent(update) : undefined;
    const label = [action, version, percent].filter(Boolean).join(" ");

    return (
        <div className="mt-auto py-2">
            {state === "error" && (
                <p role="status" className="mb-2 text-xs">
                    {issue} {t("PortableVersionKept")}
                </p>
            )}
            <Dialog>
                <DialogTrigger asChild>
                    <Button
                        aria-label={label}
                        aria-live="polite"
                        disabled={submitting || pending}
                        className="w-full justify-start gap-2">
                        <UpdateIcon className={pending ? "motion-safe:animate-spin" : ""} aria-hidden />
                        {action}
                        <span className="ml-auto text-xs">{percent ?? version}</span>
                    </Button>
                </DialogTrigger>
                <DialogContent>
                    <DialogHeader>
                        <DialogTitle>{t("PortableUpdateTitle", {version})}</DialogTitle>
                        <DialogDescription>{t("PortableUpdateDescription")}</DialogDescription>
                    </DialogHeader>
                    <DialogFooter className="gap-y-2">
                        <DialogClose asChild>
                            <Button variant="outline">{t("Cancel")}</Button>
                        </DialogClose>
                        <DialogClose asChild>
                            <Button disabled={submitting || pending} onClick={submit}>
                                {t("PortableUpdate")}
                            </Button>
                        </DialogClose>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </div>
    );
}
