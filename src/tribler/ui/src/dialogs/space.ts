import type {SpaceEstimate, SpaceRow} from "./types";

export function spaceRows({plan, moving, required}: SpaceEstimate): SpaceRow[] {
    const disks = [{label: plan.same_volume ? "SpaceShared" : "SpaceSource", disk: plan.destination}];

    if (moving && !plan.same_volume) {
        disks.push({label: "SpaceTarget", disk: plan.completion});
    }

    return disks.map(({label, disk}) => {
        if (!disk) {
            return {label, disk};
        }

        const balance = disk.free - disk.planned;
        return {
            label,
            disk,
            available: Math.max(0, balance),
            short: required === undefined ? undefined : Math.max(0, required - balance),
        };
    });
}

export function hasMoveShortfall(rows: SpaceRow[]): boolean {
    return rows.some(({label, short}) => label === "SpaceTarget" && short !== undefined && short > 0);
}
