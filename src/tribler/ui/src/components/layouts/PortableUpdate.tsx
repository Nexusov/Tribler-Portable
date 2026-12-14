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
import {downloadPercent, isPending, watchUpdate} from "./watchUpdate";
import {ReleaseLink} from "./ReleaseLink";

export function PortableUpdate({update, onChange}: PortableUpdateProps) {
    const {t} = useTranslation();
    const [submitting, setSubmitting] = useState(false);
    const {state, version, error, viaTor} = update;
    const pending = isPending(state);

    useEffect(() => {
        if (pending) {
            return watchUpdate({read: (signal) => triblerService.getPortableUpdate(signal), report: onChange, version});
        }
    }, [pending, onChange, version]);

    if (state === "current" || state === "restarting") {
        return null;
    }

    const torNotice = pending && viaTor && (
        <p role="status" className="text-xs text-muted-foreground">
            {t("PortableViaTor")}
        </p>
    );

    if (state === "checking") {
        return torNotice ? <div className="mt-auto py-2">{torNotice}</div> : null;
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
            <div className="mt-auto space-y-2 py-2 text-xs">
                <p role="status" className="text-muted-foreground">
                    {issue}
                </p>
                <ReleaseLink version={version} />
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
        <div className="mt-auto space-y-2 py-2 text-xs">
            {torNotice}
            {state === "error" && (
                <p role="status">
                    {issue} {t("PortableVersionKept")}
                </p>
            )}
            <ReleaseLink version={version} />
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
                        <div className="text-sm">
                            <ReleaseLink version={version} />
                        </div>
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
