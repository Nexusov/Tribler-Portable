import type {Download} from "@/models/download.model";
import type {MoveProps, MoveState} from "./types";

const PATH_LIMIT = 18;

export function compactPath(path: string): string {
    if (path.length <= PATH_LIMIT) {
        return path;
    }

    const root = path.match(/^(?:[A-Za-z]:|[\\/]{2}[^\\/]+)?[\\/]/)?.[0];
    const leaf = path.split(/[\\/]/).filter(Boolean).at(-1);

    if (!root || !leaf) {
        return path;
    }

    const compact = root + "…" + root.slice(-1) + leaf;
    return compact.length < path.length ? compact : path;
}

export function moveDrive({state, download}: MoveProps): string {
    const path = state === "source_unavailable" ? download.destination : download.completed_dir;
    return path.match(/^[a-z]:/i)?.[0] ?? "";
}

export function moveState(download: Download): MoveState {
    if (download.status === "STOPPED_ON_ERROR") {
        return "";
    }

    if (download.completion_move_status) {
        return download.completion_move_status;
    }

    if (download.status === "MOVING") {
        return "moving";
    }

    const finished = download.progress === 1 && download.completion_move_time > 0 && download.completion_move_source;
    return finished ? "moved" : "";
}

export function isCompletedTransfer(download: Download): boolean {
    return download.progress === 1 && !!moveState(download);
}

const messages = {
    queued: "MoveQueued",
    network: "MoveNetwork",
    denied: "MoveDenied",
    exists: "MoveExists",
    failed: "MoveFailed",
    moved: "MoveSuccess",
};

export function moveLabel({state, download}: MoveProps): string {
    const drive = moveDrive({state, download});

    switch (state) {
        case "moving":
            return download.completion_move_cross_volume ? "MoveToPath" : "MoveInProgress";
        case "space":
            return drive ? "MoveSpaceOn" : "MoveSpace";
        case "source_unavailable":
        case "unavailable":
            return drive ? "MoveDrive" : "MoveDriveUnknown";
        default:
            return messages[state];
    }
}

export function canMove(download: Download): boolean {
    return (
        !download.completion_move_target && download.status !== "MOVING" && download.completion_move_status !== "moving"
    );
}

export function hasPlannedMove(download: Download): boolean {
    return !!download.completed_dir && download.completed_dir !== download.destination;
}

export function canScheduleMove(download: Download): boolean {
    return canMove(download) && (download.progress < 1 || hasPlannedMove(download));
}
