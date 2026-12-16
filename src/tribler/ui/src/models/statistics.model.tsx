// For compile-time type checking and code completion

export interface TriblerStatistics {
    peers: number;
    tunnel_peers?: number;
    tunnel_exits?: number;
    tunnel_ready_hops?: number[];
    db_size: number;
    num_torrents: number;
    libtorrent?: {
        total_sent_bytes: number;
        total_recv_bytes: number;
        sessions: {
            hops: boolean;
            recv_bytes: number;
            sent_bytes: string;
        }[];
    };
    endpoint_version?: string;
}

export type TunnelStats = Pick<TriblerStatistics, "tunnel_exits" | "tunnel_ready_hops">;
