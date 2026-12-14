export type PortableUpdateStatus = {
    state: "checking" | "current" | "available" | "downloading" | "restarting" | "error";
    version: string | null;
    error?: "network" | "timeout" | "limited" | "invalid" | "storage" | "install" | "local";
    received?: number;
    total?: number;
    viaTor?: boolean;
};

export type TorStatus = {
    state: "idle" | "busy" | "installing" | "removing" | "error";
    installed: boolean;
    error?: PortableUpdateStatus["error"];
};
