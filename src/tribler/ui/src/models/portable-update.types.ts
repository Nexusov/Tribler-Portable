export type PortableUpdateStatus = {
    state: "checking" | "current" | "available" | "downloading" | "restarting" | "error";
    version: string | null;
    error?: "network" | "timeout" | "limited" | "invalid" | "storage" | "install" | "local";
    received?: number;
    total?: number;
};
