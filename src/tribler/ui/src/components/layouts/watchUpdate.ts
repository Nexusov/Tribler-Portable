import type {WatchUpdateOptions} from "./types";
import type {PortableUpdateStatus} from "@/models/portable-update.types";

const POLL_INTERVAL_MS = 1000;

export function downloadPercent({received, total}: Pick<PortableUpdateStatus, "received" | "total">) {
    if (received === undefined || !total) {
        return;
    }

    return `${Math.floor((100 * received) / total)}%`;
}

export function watchUpdate({read, report, version = null}: WatchUpdateOptions) {
    const controller = new AbortController();
    const {signal} = controller;

    async function poll() {
        try {
            const status = await read(signal);

            if (signal.aborted) {
                return;
            }

            report(status);

            if (status.state === "checking" || status.state === "downloading") {
                timer = setTimeout(poll, POLL_INTERVAL_MS);
            }
        } catch {
            if (!signal.aborted) {
                report({state: "error", version, error: "local"});
            }
        }
    }

    let timer = setTimeout(poll, 0);
    return () => {
        clearTimeout(timer);
        controller.abort();
    };
}
