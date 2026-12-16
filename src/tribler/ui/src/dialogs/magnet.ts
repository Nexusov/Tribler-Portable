import type {MagnetLookup, MagnetRoute} from "./types";

export const MAX_MAGNET_ATTEMPTS = 2;

export function tunnelPhase(exits?: number) {
    if (exits === undefined) {
        return "WaitingForExit";
    }

    return exits > 0 ? "BuildingTunnel" : "FindingExits";
}

export function magnetPhase({hops, tunnels}: MagnetRoute) {
    if (hops === 0 || tunnels?.tunnel_ready_hops?.includes(hops)) {
        return "FindingPeers";
    }

    return tunnelPhase(tunnels?.tunnel_ready_hops ? tunnels.tunnel_exits : undefined);
}

export async function lookupMagnet({hops, signal, load, onAttempt}: MagnetLookup) {
    for (let attempt = 1; attempt <= MAX_MAGNET_ATTEMPTS && !signal.aborted; attempt++) {
        onAttempt(attempt);
        const result = await load(hops);

        if (!result || !("error" in result) || result.errorCode !== 504 || attempt === MAX_MAGNET_ATTEMPTS) {
            return result;
        }
    }
}
