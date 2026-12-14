import type {PortableUpdateStatus} from "@/models/portable-update.types";

export type PortableUpdateProps = {
    update: PortableUpdateStatus;
    onChange: (status: PortableUpdateStatus) => void;
};

export type WatchUpdateOptions = {
    read: (signal: AbortSignal) => Promise<PortableUpdateStatus>;
    report: (status: PortableUpdateStatus) => void;
    version?: string | null;
};

export type HeaderProps = {
    updating?: boolean;
};
