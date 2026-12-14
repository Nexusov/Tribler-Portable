import {Checkbox} from "@/components/ui/checkbox";
import {Input} from "@/components/ui/input";
import {Label} from "@/components/ui/label";
import {Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue} from "@/components/ui/select";
import {useTranslation} from "react-i18next";
import {useSettings} from "./useSettings";

function injectOrUpdateIPv8If(
    entry: string,
    value: string,
    previous?: {interface: string; ip: string; port: number; worker_threads?: number}[]
) {
    let updatedOrRemoved = false;
    let newIfs = [];
    if (!!previous) {
        for (var e of previous) {
            if (e.interface == entry) {
                // If we had a previous entry:
                //  a. And now we have a new value: update!
                //  b. But now the entire interface is set to nothing: skip/remove!
                if (!!value) newIfs.push({...e, ip: value});
                updatedOrRemoved = true;
            } else {
                // This wasn't modified, keep it.
                newIfs.push(e);
            }
        }
    }
    if (!updatedOrRemoved && !!value) {
        // We didn't update or remove, but we have a value set: add new!
        newIfs.push({
            interface: entry,
            ip: value,
            port: entry == "UDPIPv4" ? 8090 : 8091,
        });
    }
    return newIfs;
}

export default function Connection() {
    const {t} = useTranslation();
    const {settings, setSettings, editSettings, flush} = useSettings();

    return (
        <div onBlur={flush} className="p-5 w-full">
            <div className="grid grid-cols-2 gap-2 items-center">
                <div className="pb-2 font-semibold col-span-2">{t("P2PSettings")}</div>

                <Label htmlFor="ipv8_ipv4" className="whitespace-nowrap pr-5">
                    {t("LocalListeningInterface") + " IPv4"}
                </Label>
                <Input
                    id="ipv8_ipv4"
                    placeholder="0.0.0.0"
                    value={settings?.ipv8?.interfaces?.find((item) => item.interface === "UDPIPv4")?.ip ?? ""}
                    onChange={(event) => {
                        if (settings) {
                            editSettings({
                                ...settings,
                                ipv8: {
                                    ...settings.ipv8,
                                    interfaces: injectOrUpdateIPv8If(
                                        "UDPIPv4",
                                        event.target.value,
                                        settings?.ipv8?.interfaces
                                    ),
                                },
                            });
                        }
                    }}
                />

                <Label htmlFor="ipv8_ipv6" className="whitespace-nowrap pr-5">
                    {t("LocalListeningInterface") + " IPv6"}
                </Label>
                <Input
                    id="ipv8_ipv6"
                    placeholder="::"
                    value={settings?.ipv8?.interfaces?.find((item) => item.interface === "UDPIPv6")?.ip ?? ""}
                    onChange={(event) => {
                        if (settings) {
                            editSettings({
                                ...settings,
                                ipv8: {
                                    ...settings.ipv8,
                                    interfaces: injectOrUpdateIPv8If(
                                        "UDPIPv6",
                                        event.target.value,
                                        settings?.ipv8?.interfaces
                                    ),
                                },
                            });
                        }
                    }}
                />

                <div className="pt-5 py-2 font-semibold col-span-2">{t("ProxySettings")}</div>

                <Label htmlFor="proxy_type" className="whitespace-nowrap pr-5">
                    {t("Type")}
                </Label>
                <Select
                    onValueChange={(value) => {
                        if (settings) {
                            setSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    proxy_type: +value,
                                },
                            });
                        }
                    }}
                    value={settings ? settings.libtorrent.proxy_type.toString() : "0"}>
                    <SelectTrigger className="w-[180px]">
                        <SelectValue placeholder="Select a proxy type" />
                    </SelectTrigger>
                    <SelectContent>
                        <SelectGroup>
                            <SelectItem value="0">{t("None")}</SelectItem>
                            <SelectItem value="1">{t("Socks4")}</SelectItem>
                            <SelectItem value="2">{t("Socks5")}</SelectItem>
                            <SelectItem value="3">{t("Socks5Auth")}</SelectItem>
                            <SelectItem value="4">{t("HTTP")}</SelectItem>
                            <SelectItem value="5">{t("HTTPAuth")}</SelectItem>
                        </SelectGroup>
                    </SelectContent>
                </Select>

                <Label htmlFor="proxy_server" className="whitespace-nowrap pr-5">
                    {t("Server")}
                </Label>
                <Input
                    id="proxy_server"
                    value={(settings?.libtorrent?.proxy_server || ":").split(":")[0]}
                    onChange={(event) => {
                        if (settings) {
                            editSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    proxy_server:
                                        event.target.value +
                                        ":" +
                                        (settings.libtorrent.proxy_server.split(":")[1] ?? ""),
                                },
                            });
                        }
                    }}
                />

                <Label htmlFor="proxy_port" className="whitespace-nowrap pr-5">
                    {t("Port")}
                </Label>
                <Input
                    id="proxy_port"
                    value={(settings?.libtorrent?.proxy_server || ":").split(":")[1] ?? ""}
                    onChange={(event) => {
                        if (settings) {
                            editSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    proxy_server:
                                        settings.libtorrent.proxy_server.split(":")[0] + ":" + event.target.value,
                                },
                            });
                        }
                    }}
                />

                <Label htmlFor="proxy_user" className="whitespace-nowrap pr-5">
                    {t("Username")}
                </Label>
                <Input
                    id="proxy_user"
                    value={(settings?.libtorrent?.proxy_auth || ":").split(":")[0]}
                    onChange={(event) => {
                        if (settings) {
                            editSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    proxy_auth:
                                        event.target.value + ":" + (settings.libtorrent.proxy_auth.split(":")[1] ?? ""),
                                },
                            });
                        }
                    }}
                />

                <Label htmlFor="proxy_pass" className="whitespace-nowrap pr-5">
                    {t("Password")}
                </Label>
                <Input
                    id="proxy_pass"
                    type="password"
                    value={(settings?.libtorrent?.proxy_auth || ":").split(":")[1] ?? ""}
                    onChange={(event) => {
                        if (settings) {
                            editSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    proxy_auth: settings.libtorrent.proxy_auth.split(":")[0] + ":" + event.target.value,
                                },
                            });
                        }
                    }}
                />

                <div className="pt-5 py-2 font-semibold col-span-2">{t("BittorrentFeatures")}</div>

                <p className="col-span-2 text-sm text-muted-foreground">
                    {t(
                        "DirectBindings",
                        "Direct transfers only. Leave IPv6 blank to disable it. Port 0 selects a free port. Restart Tribler to apply changes."
                    )}
                </p>
                {(["IPv4", "IPv6"] as const).map((family) => {
                    const address = family === "IPv4" ? "listen_interface" : "listen_interface_v6";
                    const port = family === "IPv4" ? "port" : "port_v6";
                    return (
                        <div key={family} className="col-span-2 grid grid-cols-[1fr_6rem] gap-3">
                            <div>
                                <Label htmlFor={address}>
                                    {t("LocalListeningInterface")} {family}
                                </Label>
                                <Input
                                    id={address}
                                    value={settings?.libtorrent[address] ?? ""}
                                    onChange={({target}) => {
                                        if (settings) {
                                            editSettings({
                                                ...settings,
                                                libtorrent: {...settings.libtorrent, [address]: target.value.trim()},
                                            });
                                        }
                                    }}
                                />
                            </div>
                            <div>
                                <Label htmlFor={port}>
                                    {t("Port")} {family}
                                </Label>
                                <Input
                                    id={port}
                                    type="number"
                                    min={0}
                                    max={65535}
                                    value={settings?.libtorrent[port] ?? 0}
                                    onChange={({target}) => {
                                        if (settings) {
                                            editSettings({
                                                ...settings,
                                                libtorrent: {...settings.libtorrent, [port]: Number(target.value)},
                                            });
                                        }
                                    }}
                                />
                            </div>
                        </div>
                    );
                })}

                <Label htmlFor="utp" className="whitespace-nowrap pr-5">
                    {t("EnableUTP")}
                </Label>
                <Checkbox
                    id="utp"
                    className="my-2"
                    checked={!!settings?.libtorrent.utp}
                    onCheckedChange={(value) => {
                        if (settings) {
                            setSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    utp: !!value,
                                },
                            });
                        }
                    }}
                />

                <Label htmlFor="max_connections_download" className="whitespace-nowrap pr-5">
                    {t("MaxConnections")}
                </Label>
                <Input
                    id="max_connections_download"
                    type="number"
                    value={settings?.libtorrent ? settings.libtorrent.max_connections_download : 0}
                    onChange={(event) => {
                        if (settings) {
                            editSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    max_connections_download: Math.max(-1, +event.target.value),
                                },
                            });
                        }
                    }}
                />
                <div></div>
                <p className="text-xs p-0 pb-4 text-muted-foreground">{t("MinusOneIsUnlimited")}</p>

                <Label htmlFor="announce_to_all" className="whitespace-nowrap pr-5">
                    {t("EnableAnnounceAll")}
                </Label>
                <Checkbox
                    id="announce_to_all"
                    className="my-2"
                    checked={
                        settings?.libtorrent.announce_to_all_tiers !== settings?.libtorrent.announce_to_all_trackers
                            ? "indeterminate"
                            : !!settings?.libtorrent.announce_to_all_tiers
                    }
                    onCheckedChange={(value) => {
                        if (settings) {
                            setSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    announce_to_all_tiers: !!value,
                                    announce_to_all_trackers: !!value,
                                },
                            });
                        }
                    }}
                />

                <Label htmlFor="max_concurrent_http_announces" className="whitespace-nowrap pr-5">
                    {t("MaxTrackerConnections")}
                </Label>
                <Input
                    id="max_concurrent_http_announces"
                    type="number"
                    value={settings?.libtorrent ? settings?.libtorrent?.max_concurrent_http_announces : 50}
                    onChange={(event) => {
                        if (settings) {
                            editSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    max_concurrent_http_announces: Math.max(1, +event.target.value),
                                },
                            });
                        }
                    }}
                />
                <div></div>
                {settings?.libtorrent?.max_concurrent_http_announces === undefined ||
                settings.libtorrent.max_concurrent_http_announces <= 150 ? (
                    <div></div>
                ) : (
                    <Label className="whitespace-nowrap p-2 text-muted-foreground bg-secondary">
                        {t("MaxTrackerConnectionsWarning")}
                    </Label>
                )}
            </div>
        </div>
    );
}
