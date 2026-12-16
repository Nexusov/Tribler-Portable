import type {Download} from "@/models/download.model";

export type MoveState = Download["completion_move_status"] | "moved";

export type MoveProps = {
    download: Download;
    state: Exclude<MoveState, "">;
};
