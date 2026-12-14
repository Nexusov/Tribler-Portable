import type {PortableUpdateStatus} from "@/models/portable-update.types";

export type PortableUpdateProps = {
    update: PortableUpdateStatus;
    onChange: (status: PortableUpdateStatus) => void;
};

export type WatchStatusOptions<Status> = {
    read: (signal: AbortSignal) => Promise<Status>;
    report: (status: Status) => void;
    onError: () => void;
};

export type WatchUpdateOptions = Omit<WatchStatusOptions<PortableUpdateStatus>, "onError"> & {
    version?: string | null;
};

export type HeaderProps = {
    updating?: boolean;
};
