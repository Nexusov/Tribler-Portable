import type {WatchStatusOptions, WatchUpdateOptions} from "./types";
import type {PortableUpdateStatus, TorStatus} from "@/models/portable-update.types";

const POLL_INTERVAL_MS = 1000;

export function isPending(state: PortableUpdateStatus["state"] | TorStatus["state"]) {
    return ["checking", "downloading", "busy", "installing", "removing"].includes(state);
}

export function downloadPercent({received, total}: Pick<PortableUpdateStatus, "received" | "total">) {
    if (received === undefined || !total) {
        return;
    }

    return `${Math.floor((100 * received) / total)}%`;
}

export function watchUpdate({read, report, version = null}: WatchUpdateOptions) {
    return watchStatus({read, report, onError: () => report({state: "error", version, error: "local"})});
}

export function watchStatus<Status extends PortableUpdateStatus | TorStatus>({
    read,
    report,
    onError,
}: WatchStatusOptions<Status>) {
    const controller = new AbortController();
    const {signal} = controller;

    async function poll() {
        try {
            const status = await read(signal);

            if (signal.aborted) {
                return;
            }

            report(status);

            if (isPending(status.state)) {
                timer = setTimeout(poll, POLL_INTERVAL_MS);
            }
        } catch {
            if (!signal.aborted) {
                onError();
            }
        }
    }

    let timer = setTimeout(poll, 0);
    return () => {
        clearTimeout(timer);
        controller.abort();
    };
}
