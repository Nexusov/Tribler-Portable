import {useEffect, useRef, useState} from "react";
import {useNavigate} from "react-router-dom";
import toast from "react-hot-toast";
import {Button} from "./ui/button";
import {isTabActive, requestDownloadFocus} from "./download-focus";
import {PlusIcon, Cloud, File as FileIcon, Server} from "lucide-react";
import {
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuSeparator,
    DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import {
    Dialog,
    DialogClose,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from "./ui/dialog";
import type {DownloadDelivery} from "@/models/download-inbox.types";
import {triblerService} from "@/services/tribler.service";
import {isErrorDict} from "@/services/reporting";
import {Input} from "./ui/input";
import SaveAs from "@/dialogs/SaveAs";
import CreateTorrent from "@/dialogs/CreateTorrent";
import {useTranslation} from "react-i18next";
import SelectRemotePath from "@/dialogs/SelectRemotePath";

export function AddTorrent() {
    const {t} = useTranslation();
    const navigate = useNavigate();
    const fileInputRef = useRef<HTMLInputElement | null>(null);
    const uriInputRef = useRef<HTMLInputElement | null>(null);

    const [urlDialogOpen, setUrlDialogOpen] = useState<boolean>(false);
    const [remoteTorrentDialogOpen, setRemoteTorrentDialogOpen] = useState(false);
    const [createDialogOpen, setCreateDialogOpen] = useState(false);
    const [queue, setQueue] = useState<(File | string)[]>([]);
    const [dialogId, setDialogId] = useState(0);
    const [arrival, setArrival] = useState<DownloadDelivery>();
    const [current] = queue;
    const busy = urlDialogOpen || remoteTorrentDialogOpen || createDialogOpen;

    useEffect(() => {
        let lastActive = isTabActive() ? Date.now() : 0;
        const onFocus = () => {
            lastActive = Date.now();
        };

        const receive = (delivery?: DownloadDelivery) => {
            if (!delivery?.uris.length) {
                return;
            }

            setQueue((pending) => [...pending, ...delivery.uris]);
            setArrival(delivery);
        };

        const onLegacyDownload = (event: MessageEvent) => {
            const {uri} = JSON.parse(event.data);

            if (uri) {
                receive({uris: [uri]});
            }
        };

        const claim = async () => {
            try {
                receive(await triblerService.claimDownloads({last_active: lastActive, focused: isTabActive()}));
            } catch {
                // A failed offer remains in the core for redelivery or the next reconnect.
            }
        };

        window.addEventListener("focus", onFocus);
        triblerService.addEventListener("ask_add_download", onLegacyDownload);
        triblerService.addEventListener("download_pending", claim);
        triblerService.addEventListener("events_start", claim);

        if (triblerService.isOnline()) {
            claim();
        }

        return () => {
            window.removeEventListener("focus", onFocus);
            triblerService.removeEventListener("ask_add_download", onLegacyDownload);
            triblerService.removeEventListener("download_pending", claim);
            triblerService.removeEventListener("events_start", claim);
        };
    }, []);

    useEffect(() => {
        if (arrival) {
            return requestDownloadFocus({label: t("NewDownload"), marker: arrival.focus});
        }
    }, [arrival, t]);

    return (
        <>
            <DropdownMenu>
                <DropdownMenuTrigger asChild>
                    <Button className="h-10 pl-2 mb-2 w-full justify-start rounded-none">
                        <PlusIcon className="mr-2" />
                        {t("AddTorrent")}
                    </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                    <DropdownMenuItem
                        onClick={() => {
                            setUrlDialogOpen(true);
                        }}>
                        <Cloud className="mr-2 h-4 w-4" />
                        {t("ImportTorrentURL")}
                    </DropdownMenuItem>
                    <DropdownMenuItem
                        onClick={() => {
                            if (fileInputRef && fileInputRef.current) {
                                fileInputRef.current.click();
                            }
                        }}>
                        <FileIcon className="mr-2 h-4 w-4" />
                        {t("ImportTorrentFile")}
                    </DropdownMenuItem>
                    {location.hostname !== "localhost" && location.hostname !== "127.0.0.1" && (
                        <DropdownMenuItem
                            onClick={() => {
                                setRemoteTorrentDialogOpen(true);
                            }}>
                            <Server className="mr-2 h-4 w-4" />
                            {t("ImportRemoteTorrentFile")}
                        </DropdownMenuItem>
                    )}
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                        onClick={() => {
                            setCreateDialogOpen(true);
                        }}>
                        <PlusIcon className="mr-2 h-4 w-4" />
                        {t("CreateTorrent")}
                    </DropdownMenuItem>
                </DropdownMenuContent>
            </DropdownMenu>

            <Dialog open={urlDialogOpen} onOpenChange={setUrlDialogOpen}>
                <DialogContent>
                    <DialogHeader>
                        <DialogTitle>{t("MagnetDialogHeader")}</DialogTitle>
                        <DialogDescription></DialogDescription>
                    </DialogHeader>
                    <div className="grid gap-1 py-4 text-sm">
                        {t("MagnetDialogInputLabel")}
                        <div className="grid grid-cols-6 items-center gap-4">
                            <Input ref={uriInputRef} id="uri" className="col-span-5 pt-0" />
                        </div>
                    </div>
                    <DialogFooter>
                        <Button
                            variant="outline"
                            type="submit"
                            onClick={async () => {
                                const uri = uriInputRef.current?.value;

                                if (!uri) {
                                    return;
                                }

                                setUrlDialogOpen(false);
                                const response = await triblerService.getMetainfo(uri, true);

                                if (response === undefined) {
                                    toast.error(`${t("ToastErrorDownloadStart")} ${t("ToastErrorGenNetworkErr")}`);
                                } else if (isErrorDict(response)) {
                                    toast.error(`${t("ToastErrorDownloadStart")} ${response.error.message}`);
                                } else {
                                    setQueue((pending) => [...pending, uri]);
                                }
                            }}>
                            {t("Add")}
                        </Button>
                        <DialogClose asChild>
                            <Button variant="outline" type="button">
                                {t("Cancel")}
                            </Button>
                        </DialogClose>
                    </DialogFooter>
                </DialogContent>
            </Dialog>

            <SelectRemotePath
                initialPath={""}
                selectDir={false}
                open={remoteTorrentDialogOpen}
                onOpenChange={setRemoteTorrentDialogOpen}
                onSelect={(path) => {
                    const uri = `file:///${path.replace(/\\/g, "/")}`;
                    setQueue((pending) => [...pending, uri]);
                }}
                filterFn={(path) => path.dir || path.name.endsWith(".torrent")}
            />

            {current && !busy && (
                <SaveAs
                    key={dialogId}
                    open
                    onOpenChange={(open) => {
                        if (!open) {
                            setArrival(undefined);
                            setQueue((pending) => pending.slice(1));
                            setDialogId((id) => id + 1);
                        }
                    }}
                    torrent={typeof current === "string" ? undefined : current}
                    uri={typeof current === "string" ? current : undefined}
                />
            )}

            <CreateTorrent open={createDialogOpen} onOpenChange={setCreateDialogOpen} />

            <input
                style={{display: "none"}}
                ref={fileInputRef}
                type="file"
                accept=".torrent"
                onChange={async (event) => {
                    if (!event.target.files || event.target.files.length === 0) {
                        return;
                    }
                    const files = Array.from(event.target.files as ArrayLike<File>);
                    event.target.value = "";
                    const settings = await triblerService.getSettings();

                    if (settings === undefined) {
                        toast.error(`${t("ToastErrorDownloadStart")} ${t("ToastErrorGenNetworkErr")}`);
                        return;
                    } else if (isErrorDict(settings)) {
                        toast.error(`${t("ToastErrorDownloadStart")} ${settings.error.message}`);
                        return;
                    }

                    if (settings.libtorrent.ask_download_settings || !settings.libtorrent.download_defaults.anonymity_enabled) {
                        setQueue((pending) => [...pending, ...files]);
                    } else {
                        for (let file of files) {
                            (async () => {
                                const response = await triblerService.startDownloadFromFile(file);
                                if (response === undefined) {
                                    toast.error(`${t("ToastErrorDownloadStart")} ${t("ToastErrorGenNetworkErr")}`);
                                } else if (isErrorDict(response)) {
                                    toast.error(`${t("ToastErrorDownloadStart")} ${response.error.message}`);
                                }
                            })();
                        }
                    }
                    navigate("/downloads/all");
                }}
                multiple
            />
        </>
    );
}
