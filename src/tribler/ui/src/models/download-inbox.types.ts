export type TabActivity = {last_active: number; focused: boolean};
export type DownloadOffer = {id: string; uris: string[]} | {id?: never};
export type DownloadReceipt = {accepted: boolean; focus?: string | null};
export type DownloadDelivery = {uris: string[]; focus?: string | null};
