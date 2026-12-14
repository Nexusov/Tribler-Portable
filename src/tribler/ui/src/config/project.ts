export const forkAuthor = "Nexusov";
export const authorProfile = `https://github.com/${forkAuthor}`;
export const portableRepository = `${authorProfile}/Tribler-Portable`;
export const triblerRepository = "https://github.com/Tribler/tribler";
export const triblerVersion = "8.4.3";
export const libtorrentVersion = "2.1.3";
export const triblerRelease = `${triblerRepository}/releases/tag/v${triblerVersion}`;

export function releaseUrl(version: string | null) {
    const releases = `${portableRepository}/releases`;

    return version && /^\d+\.\d+\.\d+$/.test(version) ? `${releases}/tag/v${version}` : `${releases}/latest`;
}
