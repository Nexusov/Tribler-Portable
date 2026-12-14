import {useEffect, useState} from "react";
import {useTranslation} from "react-i18next";
import {HttpStatusCode, isAxiosError} from "axios";
import {isPending, watchStatus} from "@/components/layouts/watchUpdate";
import {Button} from "@/components/ui/button";
import type {TorStatus} from "@/models/portable-update.types";
import {triblerService} from "@/services/tribler.service";

export function TorUpdateFiles() {
    const {t} = useTranslation();
    const [status, setStatus] = useState<TorStatus | null>();
    const [submitting, setSubmitting] = useState(false);
    const polling = status === undefined || (status !== null && isPending(status.state));
    const pending = submitting || polling;

    useEffect(() => {
        if (polling) {
            return watchStatus<TorStatus>({
                read: (signal) => triblerService.getTorStatus(signal),
                report: setStatus,
                onError: () => setStatus(null),
            });
        }
    }, [polling]);

    async function toggleInstalled() {
        if (pending) {
            return;
        }

        if (!status) {
            setStatus(undefined);
            return;
        }

        setSubmitting(true);
        try {
            setStatus(await triblerService.setTorInstalled(!status.installed));
        } catch (error) {
            // A concurrent update can start after this page loads. Read back the current state.
            const conflict = isAxiosError(error) && error.response?.status === HttpStatusCode.Conflict;
            setStatus(conflict ? undefined : null);
        } finally {
            setSubmitting(false);
        }
    }

    function actionLabel() {
        if (status === null) {
            return t("PortableRetry");
        }

        if (pending) {
            return t(`PortableTor.${submitting || !status ? "busy" : status.state}`);
        }

        return t(status?.installed ? "PortableTor.remove" : "PortableTor.download");
    }

    return (
        <section className="space-y-2 border-t pt-4">
            <h3 className="font-semibold">Tor</h3>
            <p className="text-sm">{t("PortableTor.description")}</p>
            <Button
                type="button"
                variant="outline"
                className="aria-disabled:cursor-wait aria-disabled:opacity-70"
                aria-live="polite"
                aria-disabled={pending}
                onClick={toggleInstalled}>
                {actionLabel()}
            </Button>
            {(status === null || status?.state === "error") && (
                <p role="alert" className="text-sm">
                    {t(status === null ? "PortableUpdateIssue.local" : "PortableTor.failed")}
                </p>
            )}
        </section>
    );
}
