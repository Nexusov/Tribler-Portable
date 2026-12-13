type DownloadFile = {infohash: string; index: number};
export type FilePriority = DownloadFile & {priority: number};
export type FileRename = DownloadFile & {name: string};
