import type {DownloadConfig} from "@/models/downloadconfig.model";
import type {TriblerService} from "@/services/tribler.service";

export type DialogDownloadConfig = DownloadConfig & {anon_hops: number};

export type MagnetLookup = {
    hops: number;
    signal: AbortSignal;
    load: (hops: number) => ReturnType<TriblerService["getMetainfo"]>;
    onAttempt: (attempt: number) => void;
};
