import type {Download} from "@/models/download.model";
import type {TunnelStats} from "@/models/statistics.model";
import type {DownloadConfig} from "@/models/downloadconfig.model";
import type {TriblerService} from "@/services/tribler.service";

export type DialogDownloadConfig = DownloadConfig & {anon_hops: number};

export type MagnetRoute = {hops: number; tunnels?: TunnelStats};

export type MagnetLookup = {
    hops: number;
    signal: AbortSignal;
    load: (hops: number) => ReturnType<TriblerService["getMetainfo"]>;
    onAttempt: (attempt: number) => void;
};

export type DiskSpace = {free: number; planned: number};

export type SpacePlan = {
    destination: DiskSpace | null;
    completion: DiskSpace | null;
    same_volume: boolean;
    incomplete: boolean;
};

export type SpaceEstimate = {
    plan: SpacePlan;
    moving: boolean;
    required?: number;
};

export type SpaceRow = {
    label: string;
    disk: DiskSpace | null;
    available?: number;
    short?: number;
};

export type SpaceRequest = {
    directory: string;
    completed_dir?: string;
    signal: AbortSignal;
};

export type MoveSelection = {
    mode: "now" | "after";
    downloads: Download[];
};

export type MoveStorageProps = {
    selection: MoveSelection;
    onClose: () => void;
    onRefresh?: () => void;
};

export type ScheduleMove = {infohash: string; path: string};
