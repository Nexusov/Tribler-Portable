import {useInterval} from "@/hooks/useInterval";
import {formatBytes} from "@/lib/utils";
import {ipv8Service} from "@/services/ipv8.service";
import {isErrorDict} from "@/services/reporting";
import {triblerService} from "@/services/tribler.service";
import {DesktopIcon, DoubleArrowDownIcon, DoubleArrowUpIcon, GlobeIcon} from "@radix-ui/react-icons";
import {HatGlasses} from "lucide-react";
import {AxiosResponse} from "axios";
import {useEffect, useRef, useState} from "react";
import {useTranslation} from "react-i18next";
import {EasyTooltip} from "../ui/tooltip";
import type {TriblerStatistics, TunnelStats} from "@/models/statistics.model";

export const AnonStatus = {
    // (color: string, translationKey: string)
    Disabled: ["gray", "AnonStatusDisabled"],
    NoPeers: ["#FF2D3F", "AnonStatusNoPeers"],
    OnlyRelays: ["#FFA72D", "AnonStatusOnlyRelays"],
    HasExits: ["#83CD51", "AnonStatusHasExits"],
} satisfies Readonly<Record<string, [string, string]>>;

function getAnonymityStatus({tunnel_peers, tunnel_exits}: TriblerStatistics) {
    if (tunnel_exits === undefined) {
        return AnonStatus.Disabled;
    }

    if (tunnel_exits > 0) {
        return AnonStatus.HasExits;
    }

    return tunnel_peers ? AnonStatus.OnlyRelays : AnonStatus.NoPeers;
}

export function Footer({onTunnelChange}: {onTunnelChange: (stats?: TunnelStats) => void}) {
    const {t} = useTranslation();

    const [statistics, setStatistics] = useState<TriblerStatistics>({peers: 0, db_size: 0, num_torrents: 0});
    const [speeds, setSpeeds] = useState({up: 0, down: 0});
    const [interactions, setInteractions] = useState(0);
    const anonymityStatus = getAnonymityStatus(statistics);

    const lastSample = useRef(0);

    useInterval(
        async () => {
            let prevUp = statistics?.libtorrent?.total_sent_bytes || 0;
            let prevDown = statistics?.libtorrent?.total_recv_bytes || 0;

            const response = await triblerService.getTriblerStatistics();

            if (!response || isErrorDict(response)) {
                onTunnelChange();
                setStatistics(({tunnel_exits, tunnel_peers, tunnel_ready_hops, ...previous}) => previous);
                return;
            }

            const now = performance.now();
            const elapsed = lastSample.current ? (now - lastSample.current) / 1000 : 0;
            lastSample.current = now;
            setStatistics(response);
            onTunnelChange(response);
            setSpeeds({
                up: elapsed ? Math.max(0, (response.libtorrent?.total_sent_bytes ?? 0) - prevUp) / elapsed : 0,
                down: elapsed ? Math.max(0, (response.libtorrent?.total_recv_bytes ?? 0) - prevDown) / elapsed : 0,
            });
        },
        5000,
        true
    );

    useEffect(() => {
        const interceptor = (response: AxiosResponse) => {
            if (response.status >= 200 && response.status < 300) {
                setInteractions((n) => n + 1);
                setTimeout(() => {
                    setInteractions((n) => n - 1);
                }, 500);
            }
            return response;
        };
        const removeTribler = triblerService.addResponseInterceptor(interceptor);
        const removeIPv8 = ipv8Service.addResponseInterceptor(interceptor);
        return () => {
            removeTribler();
            removeIPv8();
        };
    }, []);

    return (
        <div className="border-t-[1px] border-neutral-300 dark:border-neutral-500 justify-items-end bottom-0">
            <div className="h-6 flex flex-row items-center">
                <div className="flex items-stretch"></div>

                <EasyTooltip content={t("TotalDownloadSpeed")}>
                    <div className="flex items-center mx-1">
                        <DoubleArrowDownIcon className="w-4 mr-1" />
                        <span className="text-xs text-muted-foreground pr-1 select-none">
                            {formatBytes(speeds.down)}/s
                            <span className="hidden sm:inline">
                                {" "}
                                ({formatBytes(statistics?.libtorrent?.total_recv_bytes || 0)})
                            </span>
                        </span>
                    </div>
                </EasyTooltip>
                <p className="text-sm text-muted-foreground/50">|</p>
                <EasyTooltip content={t("TotalUploadSpeed")}>
                    <div className="flex items-center mx-1">
                        <DoubleArrowUpIcon className="w-4 mr-1" />
                        <span className="text-xs text-muted-foreground pr-1 select-none">
                            {formatBytes(speeds.up)}/s
                            <span className="hidden sm:inline">
                                {" "}
                                ({formatBytes(statistics?.libtorrent?.total_sent_bytes || 0)})
                            </span>
                        </span>
                    </div>
                </EasyTooltip>
                <p className="text-sm text-muted-foreground/50">|</p>
                <EasyTooltip content={t("TriblerPeers", {peers: statistics?.peers})}>
                    <div className="flex items-center ml-1">
                        {statistics?.peers >= 0 && statistics?.peers < 5 && (
                            <GlobeIcon color="#FF2D3F" className="w-4 mr-1" />
                        )}
                        {statistics?.peers >= 5 && statistics?.peers < 10 && (
                            <GlobeIcon color="#FFA72D" className="w-4 mr-1" />
                        )}
                        {statistics?.peers >= 10 && <GlobeIcon color="#83CD51" className="w-4 mr-1" />}
                    </div>
                </EasyTooltip>
                <EasyTooltip content={t(anonymityStatus[1])}>
                    <div className="flex items-center mr-1 gap-1">
                        <HatGlasses size={15} color={anonymityStatus[0]} aria-hidden />
                        {statistics.tunnel_exits !== undefined && (
                            <span className="text-xs text-muted-foreground text-nowrap">
                                {t("TunnelExits", {exits: statistics.tunnel_exits, defaultValue: "Exits {{exits}}"})}
                            </span>
                        )}
                    </div>
                </EasyTooltip>
                <p className="text-sm text-muted-foreground/50">|</p>
                <EasyTooltip content={t("BackendCommunication")}>
                    <div className="flex items-center mx-1">
                        {interactions == 0 && <DesktopIcon color={undefined} className="w-4 mr-1" />}
                        {interactions != 0 && <DesktopIcon color="#567DD8" className="w-4 mr-1" />}
                    </div>
                </EasyTooltip>
            </div>
        </div>
    );
}
