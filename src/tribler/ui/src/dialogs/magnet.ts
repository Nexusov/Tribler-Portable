import type {MagnetLookup} from "./types";

export const MAX_MAGNET_ATTEMPTS = 2;

export async function lookupMagnet({hops, signal, load, onAttempt}: MagnetLookup) {
    for (let attempt = 1; attempt <= MAX_MAGNET_ATTEMPTS && !signal.aborted; attempt++) {
        onAttempt(attempt);
        const result = await load(hops);

        if (!result || !("error" in result) || result.errorCode !== 504 || attempt === MAX_MAGNET_ATTEMPTS) {
            return result;
        }
    }
}
