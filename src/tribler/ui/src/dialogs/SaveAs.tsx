import SimpleTable, {getHeader} from "@/components/ui/simple-table";
import {useContext, useEffect, useMemo, useRef, useState} from "react";
import {TunnelContext} from "@/contexts/TunnelContext";
import toast from "react-hot-toast";
import {triblerService} from "@/services/tribler.service";
import {isErrorDict} from "@/services/reporting";
import {filesToTree, fixTreeProps, formatBytes, getSelectedFilesFromTree, unwrapMagnetSO} from "@/lib/utils";
import {
    Dialog,
    DialogClose,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from "@/components/ui/dialog";
import {Button} from "@/components/ui/button";
import {DialogProps} from "@radix-ui/react-dialog";
import {JSX} from "react/jsx-runtime";
import {Checkbox} from "@/components/ui/checkbox";
import {Label} from "@/components/ui/label";
import {Slider} from "@/components/ui/slider";
import {ColumnDef, Row} from "@tanstack/react-table";
import {useNavigate} from "react-router-dom";
import {Settings} from "@/models/settings.model";
import {SpaceTable} from "./SpaceTable";
import {spaceRows} from "./space";
import {useTranslation} from "react-i18next";
import {TFunction} from "i18next";
import {CompletionFolder} from "@/components/completion-folder";
import {PathInput} from "@/components/path-input";
import {ChevronDown, ChevronRight, AlertTriangle} from "lucide-react";
import {FileTreeItem} from "@/models/file.model";
import {DownloadConfig} from "@/models/downloadconfig.model";
import {Icons} from "@/components/icons";
import {lookupMagnet, magnetPhase, MAX_MAGNET_ATTEMPTS} from "./magnet";
import type {DialogDownloadConfig, SpacePlan} from "./types";

const SPACE_EDIT_DELAY_MS = 200;
const SPACE_REFRESH_MS = 15000;

function startDownloadCallback(response: any, t: TFunction) {
    // We have to receive a translation function. Otherwise, we violate React's hook scoping.
    if (response === undefined) {
        toast.error(`${t("ToastErrorDownloadStart")} ${t("ToastErrorGenNetworkErr")}`);
    } else if (isErrorDict(response)) {
        toast.error(`${t("ToastErrorDownloadStart")} ${response.error.message}`);
    }
}

const getFileColumns = ({
    onSelectedFiles,
}: {
    onSelectedFiles: (row: Row<FileTreeItem>) => void;
}): ColumnDef<FileTreeItem>[] => [
    {
        accessorKey: "name",
        header: getHeader("Name", true, true, true),
        filterFn: (row, columnId, filterValue) => {
            return row.original.name.includes(filterValue);
        },
        cell: ({row}) => {
            return (
                <div
                    className="flex text-start items-center"
                    style={{
                        paddingLeft: `${row.depth * 2}rem`,
                    }}>
                    {row.original.subRows && row.original.subRows.length > 0 && (
                        <button onClick={row.getToggleExpandedHandler()}>
                            {row.getIsExpanded() ? (
                                <ChevronDown size="16" color="#777"></ChevronDown>
                            ) : (
                                <ChevronRight size="16" color="#777"></ChevronRight>
                            )}
                        </button>
                    )}
                    <span className="break-all line-clamp-1">{row.original.name}</span>
                </div>
            );
        },
    },
    {
        accessorKey: "size",
        header: getHeader("Size"),
        cell: ({row}) => {
            return (
                <div className="flex items-center">
                    <Checkbox
                        className="mr-2"
                        checked={row.original.included}
                        onCheckedChange={() => onSelectedFiles(row)}></Checkbox>
                    <span>{formatBytes(row.original.size)}</span>
                </div>
            );
        },
    },
];

interface SaveAsProps {
    uri?: string;
    torrent?: File;
}

const toggleTree = (tree: FileTreeItem, included: boolean = true) => {
    if (tree.subRows && tree.subRows.length) {
        for (const item of tree.subRows) {
            toggleTree(item, included);
        }
    }
    tree.included = included;
};

export default function SaveAs(props: SaveAsProps & JSX.IntrinsicAttributes & DialogProps) {
    const {uri, torrent} = props;
    const isMagnet = !torrent && !!uri?.startsWith("magnet:");

    const {t} = useTranslation();

    const [settings, setSettings] = useState<Settings | undefined>();
    const [error, setError] = useState<string | undefined>();
    const [warning, setWarning] = useState<string | undefined>();
    const [exists, setExists] = useState<boolean>(false);
    const [description, setDescription] = useState<string>("");
    const [files, setFiles] = useState<FileTreeItem[]>([]);
    const dialogSignal = useRef<AbortSignal | undefined>(undefined);
    const lookupController = useRef<AbortController | undefined>(undefined);
    const [attempt, setAttempt] = useState(1);
    const tunnels = useContext(TunnelContext);
    const [starting, setStarting] = useState(false);
    const [spaceWarning, setSpaceWarning] = useState("");
    const downloadButton = useRef<HTMLButtonElement>(null);
    const [plan, setPlan] = useState<SpacePlan | null>();

    function OnSelectedFilesChange(row: Row<FileTreeItem>) {
        toggleTree(row.original, !row.original.included);
        fixTreeProps(files[0]);
        setFiles([...files]);
        setParams({
            ...params,
            selected_files: getSelectedFilesFromTree(files[0]),
        });
    }

    const fileColumns = useMemo(
        () => getFileColumns({onSelectedFiles: OnSelectedFilesChange}),
        [OnSelectedFilesChange]
    );
    const [params, setParams] = useState<DialogDownloadConfig>({
        destination: "",
        anon_hops: 0,
        selected_files: undefined,
        safe_seeding: false,
        auto_managed: undefined,
    });

    const torrentSize = useMemo(() => {
        const selected = new Set(params.selected_files);
        const remaining = [...files];
        let total = 0;
        while (remaining.length) {
            const file = remaining.pop();
            if (file?.subRows?.length) {
                for (const child of file.subRows) {
                    remaining.push(child);
                }
            } else if (file && selected.has(file.index)) {
                total += file.size;
            }
        }
        return total;
    }, [files, params.selected_files]);

    const directory = params.destination || settings?.libtorrent.download_defaults.saveas || "";
    const {completed_dir} = params;
    const moving = !!completed_dir;
    const required = files.length ? torrentSize : undefined;

    useEffect(() => {
        if (!props.open || !directory || starting) {
            return;
        }

        setPlan(undefined);
        const controller = new AbortController();
        const {signal} = controller;
        let timer = window.setTimeout(refresh, SPACE_EDIT_DELAY_MS);

        async function refresh() {
            const estimate = await triblerService.getSpacePlan({directory, completed_dir, signal});

            if (!signal.aborted) {
                setPlan(estimate);
                timer = window.setTimeout(refresh, SPACE_REFRESH_MS);
            }
        }

        return () => {
            controller.abort();
            window.clearTimeout(timer);
        };
    }, [props.open, directory, completed_dir, starting]);

    const navigate = useNavigate();

    useEffect(() => {
        if (!props.open || (!uri && !torrent)) {
            return;
        }

        const controller = new AbortController();
        dialogSignal.current = controller.signal;

        async function reload() {
            setSettings(undefined);
            setDescription("");
            setWarning(undefined);
            setSpaceWarning("");
            setStarting(false);
            setError(undefined);
            setExists(false);
            setFiles([]);
            const newSettings = await triblerService.getSettings();
            if (controller.signal.aborted) {
                return;
            }

            if (newSettings === undefined) {
                setError(`${t("ToastErrorGetSettings")} ${t("ToastErrorGenNetworkErr")}`);
                return;
            } else if (isErrorDict(newSettings)) {
                setError(`${t("ToastErrorGetSettings")} ${newSettings.error.message}`);
                return;
            }
            const safeSeeding =
                triblerService.strictAnonymityActive || newSettings.libtorrent.download_defaults.safeseeding_enabled;
            const safeDownloading =
                triblerService.strictAnonymityActive || newSettings.libtorrent.download_defaults.anonymity_enabled;
            const initial: DialogDownloadConfig = {
                destination: newSettings?.libtorrent.download_defaults.saveas ?? "",
                completed_dir: newSettings?.libtorrent.download_defaults.completed_dir ?? "",
                anon_hops: safeDownloading ? newSettings.libtorrent.download_defaults.number_hops || 1 : 0,
                safe_seeding: safeSeeding,
                selected_files: undefined,
                auto_managed: newSettings?.libtorrent.download_defaults.auto_managed === true,
            };
            setSettings(newSettings);
            setParams(initial);

            if (newSettings.libtorrent.ask_download_settings === false && initial.anon_hops) {
                startDownload(initial);
                return;
            }

            await loadMetadata(initial.anon_hops);
        }
        reload();

        return () => {
            controller.abort();
            lookupController.current?.abort();
        };
    }, [props.open, uri, torrent]);

    async function loadMetadata(hops: number) {
        lookupController.current?.abort();
        lookupController.current = new AbortController();
        const {signal} = lookupController.current;
        setError(undefined);

        let response;
        if (torrent) {
            response = await triblerService.getMetainfoFromFile(torrent);
        } else if (uri && isMagnet) {
            response = await lookupMagnet({
                hops,
                signal,
                onAttempt: setAttempt,
                load: (route) => triblerService.getMetainfo(uri, false, {signal, hops: route}),
            });
        } else if (uri) {
            response = await triblerService.getMetainfo(uri, false, {signal});
        }

        if (signal.aborted) {
            return;
        }

        if (response === undefined) {
            setError(`${t("ToastErrorGetMetainfo")} ${t("ToastErrorGenNetworkErr")}`);
            return;
        }

        if (isErrorDict(response)) {
            const {peers, message} = response.error;

            if (isMagnet && response.errorCode === 504 && peers !== undefined) {
                const noPeers = response.error.no_tunnel ? "MagnetNoTunnel" : "MagnetNoPeers";
                setError(peers === 0 ? t(noPeers) : t("MagnetPeersTimeout", {peers}));
                return;
            }

            setError(`${t("ToastErrorGetMetainfo")} ${message}`);
            return;
        }

        if (!response.files.length) {
            setError(t("ToastErrorGetMetainfo"));
            return;
        }

        const selected = isMagnet ? new URLSearchParams(uri).get("so") : null;
        const tree = filesToTree(
            response.files.sort((a, b) => (a.name > b.name ? 1 : -1)),
            response.name,
            selected === null ? new Set() : unwrapMagnetSO(selected)
        );
        setFiles(tree);
        setParams((prev) => ({...prev, selected_files: getSelectedFilesFromTree(tree[0]), only_metadata: false}));
        setExists(response.download_exists);
        setDescription(response.description);
        setWarning(
            "valid_certificate" in response && !response.valid_certificate ? t("HTTPSCertificateInvalid") : undefined
        );
    }

    function changeHops(hops: number) {
        if (
            hops === params.anon_hops ||
            starting ||
            !settings ||
            (hops === 0 && triblerService.strictAnonymityActive)
        ) {
            return;
        }

        setParams((prev) => ({...prev, anon_hops: hops, safe_seeding: hops > 0 || prev.safe_seeding}));

        if (!isMagnet || files.length > 0) {
            return;
        }

        void loadMetadata(hops);
    }

    async function confirmDownload() {
        const signal = dialogSignal.current;

        if (disabled || !signal || signal.aborted) {
            return;
        }

        if (canStartWithoutMetadata) {
            lookupController.current?.abort();
        }

        setStarting(true);
        const estimate = await triblerService.getSpacePlan({directory, completed_dir, signal});

        if (signal.aborted) {
            return;
        }

        setPlan(estimate);
        const warnings: string[] = [];

        if (estimate) {
            for (const {label, disk, short} of spaceRows({plan: estimate, moving, required})) {
                if (!disk) {
                    warnings.push(t(label) + " · " + t("SpaceUnavailable"));
                } else if (short) {
                    warnings.push(t(label) + " · " + t("SpaceShort") + " " + formatBytes(short));
                }
            }
        } else {
            warnings.push(t("SpaceCheckFailed"));
        }

        if (warnings.length) {
            setSpaceWarning(warnings.join("\n"));
            return;
        }

        startDownload({...params, destination: directory});
    }

    function startDownload(config: DownloadConfig) {
        if (torrent) {
            triblerService
                .startDownloadFromFile(torrent, config)
                .then((response) => startDownloadCallback(response, t));
        } else if (uri) {
            triblerService.startDownload(uri, config).then((response) => startDownloadCallback(response, t));
        }

        props.onOpenChange?.(false);
        navigate("/downloads/all");
    }

    const missingCompletionFolder = params.completed_dir === undefined;
    const canStartWithoutMetadata = isMagnet && !!settings && files.length === 0;
    const isDirect = !!settings && params.anon_hops === 0;
    const waitingForFiles = !error && files.length === 0;
    const disabled = exists || !settings || starting || missingCompletionFolder || (!files.length && !isMagnet);
    const showBackgroundHint = canStartWithoutMetadata && !disabled;
    const startDescription =
        [
            isDirect && "direct-download-warning",
            showBackgroundHint && "magnet-background",
            exists && "duplicate-torrent",
        ]
            .filter(Boolean)
            .join(" ") || undefined;
    const method = t(params.anon_hops !== 0 ? "anonymously" : "directly");

    return (
        <Dialog {...props}>
            <DialogContent className="max-h-[95dvh] max-w-5xl grid-cols-1 overflow-y-auto">
                <DialogHeader>
                    <DialogTitle>{t("DownloadTorrent")}</DialogTitle>
                    <DialogDescription className="break-all text-xs max-w-4xl line-clamp-2">
                        {uri ?? torrent?.name ?? ""}
                    </DialogDescription>
                </DialogHeader>

                <div className="contents" inert={starting}>
                    {description && (
                        <div className="flex items-center">
                            <Label className="whitespace-nowrap mr-5">{t("Description")}</Label>
                            <div className="text-sm">{description}</div>
                        </div>
                    )}
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                        <Label className="sm:min-w-48">{t("Destination")}</Label>
                        <PathInput
                            label={t("Destination")}
                            path={directory}
                            onPathChange={(path) => setParams({...params, destination: path})}
                        />
                    </div>

                    {settings && (
                        <CompletionFolder
                            defaults={settings.libtorrent.download_defaults}
                            onDownloadPath={(completed_dir) => setParams((previous) => ({...previous, completed_dir}))}
                        />
                    )}

                    <div role="status" className="min-w-0 empty:hidden">
                        {plan === null && <p className="text-sm">{t("SpaceCheckFailed")}</p>}
                        {plan && <SpaceTable plan={plan} moving={moving} required={required} />}
                    </div>

                    {error === undefined && files.length > 0 && (
                        <>
                            <SimpleTable
                                data={files}
                                columns={fileColumns}
                                allowSelectCheckbox={true}
                                expandable={true}
                                style={{maxHeight: 200}}
                            />
                            {exists && (
                                <span id="duplicate-torrent" className="text-center text-tribler text-sm" role="status">
                                    {t("DownloadExists")}
                                </span>
                            )}
                        </>
                    )}

                    {waitingForFiles && !starting && (
                        <div className="flex items-center justify-center gap-2 pt-3 text-center text-sm" role="status">
                            <Icons.spinner aria-hidden="true" className="size-4 shrink-0 motion-reduce:animate-none" />
                            {!settings ? (
                                t("LoadingSettings")
                            ) : isMagnet ? (
                                <span>
                                    {t(magnetPhase({hops: params.anon_hops, tunnels}))}
                                    <span className="text-muted-foreground">
                                        {" · "}
                                        {t("MagnetAttempt", {attempt, total: MAX_MAGNET_ATTEMPTS})}
                                    </span>
                                </span>
                            ) : (
                                t("LoadingTorrent", {method})
                            )}
                        </div>
                    )}
                    {error !== undefined && (
                        <div className="flex flex-wrap items-center justify-center gap-3 text-center text-sm">
                            <span className="text-tribler" role="alert">
                                {error}
                            </span>
                            {canStartWithoutMetadata && (
                                <Button
                                    type="button"
                                    variant="outline"
                                    disabled={starting}
                                    onClick={() => loadMetadata(params.anon_hops)}>
                                    {t("PortableRetry")}
                                </Button>
                            )}
                        </div>
                    )}

                    {showBackgroundHint && (
                        <p id="magnet-background" className="text-center text-sm text-muted-foreground">
                            {t(error ? "MagnetContinue" : "MagnetBackground")}
                        </p>
                    )}

                    <div className="flex items-center space-x-2 mt-2">
                        <Checkbox
                            checked={params.auto_managed || false}
                            id="auto_managed"
                            onCheckedChange={(value) => setParams({...params, auto_managed: !!value})}
                        />
                        <label
                            htmlFor="auto_managed"
                            className="text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70">
                            {t("AutoManageEnable")}
                        </label>
                    </div>
                    <div className="grid grid-cols-[auto_1fr] items-center gap-x-2 gap-y-1 sm:grid-cols-[auto_1fr_auto]">
                        <Checkbox
                            checked={params.anon_hops !== 0}
                            disabled={!settings || starting || triblerService.strictAnonymityActive}
                            onCheckedChange={(value) =>
                                changeHops(value ? settings?.libtorrent.download_defaults.number_hops || 1 : 0)
                            }
                            id="download_anonymous"
                            aria-describedby={isDirect ? "direct-download-warning" : undefined}
                        />
                        <label
                            htmlFor="download_anonymous"
                            className="text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70">
                            {t("DownloadAnon")}
                        </label>
                        <div className="relative col-start-2 my-3 sm:col-start-3 sm:row-start-1 sm:my-0">
                            <Slider
                                className="w-full sm:w-64"
                                value={[params.anon_hops]}
                                min={triblerService.strictAnonymityActive ? 1 : 0}
                                max={3}
                                step={1}
                                disabled={!settings || starting}
                                onValueChange={([hops]) => changeHops(hops)}
                            />
                            <label className="absolute left-0 text-xs">
                                {params.anon_hops == 0
                                    ? ""
                                    : params.anon_hops == 1
                                      ? t("OneHop")
                                      : params.anon_hops == 2
                                        ? t("TwoHops")
                                        : t("ThreeHops")}
                            </label>
                        </div>
                        <p
                            id="direct-download-warning"
                            role="status"
                            className="col-start-2 row-start-2 text-sm text-red-700 empty:hidden dark:text-red-400 sm:col-end-4">
                            {isDirect && t("DirectDownloadWarning")}
                        </p>
                    </div>
                    <div className="flex items-center space-x-2">
                        <Checkbox
                            checked={params.safe_seeding}
                            onCheckedChange={(value) => setParams({...params, safe_seeding: !!value})}
                            disabled={params.anon_hops !== 0}
                            id="seed_anonymous"
                        />
                        <label
                            htmlFor="seed_anonymous"
                            className="text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70">
                            {t("SeedAnon")}
                        </label>
                    </div>
                    {canStartWithoutMetadata && (
                        <div className="flex items-center space-x-2">
                            <Checkbox
                                checked={!!params.only_metadata}
                                onCheckedChange={(value) => setParams({...params, only_metadata: !!value})}
                                id="only_metadata"
                            />
                            <label htmlFor="only_metadata" className="text-sm font-medium leading-none">
                                {t("StopAfterMetadata")}
                            </label>
                        </div>
                    )}
                </div>
                <DialogFooter className="gap-y-2">
                    {starting && !spaceWarning && (
                        <span className="self-center text-sm text-muted-foreground" role="status">
                            {t("CheckingSpace")}
                        </span>
                    )}
                    {warning && (
                        <div className="flex flex-row text-muted-foreground space-x-2">
                            <AlertTriangle className="self-center" />
                            <label className="whitespace-pre-line text-xs self-center">{warning}</label>
                        </div>
                    )}
                    <Button
                        variant="outline"
                        type="submit"
                        className="h-auto min-h-9 whitespace-normal"
                        ref={downloadButton}
                        aria-describedby={startDescription}
                        onClick={confirmDownload}
                        disabled={disabled}>
                        {canStartWithoutMetadata ? t("StartMagnet", "Start magnet without metadata") : t("Download")}
                    </Button>
                    <DialogClose asChild>
                        <Button variant="outline" type="button">
                            {t("Cancel")}
                        </Button>
                    </DialogClose>
                </DialogFooter>
                <Dialog
                    open={props.open && !!spaceWarning}
                    onOpenChange={(open) => {
                        if (!open) {
                            setSpaceWarning("");
                            setStarting(false);

                            if (canStartWithoutMetadata && !error) {
                                void loadMetadata(params.anon_hops);
                            }
                        }
                    }}>
                    <DialogContent
                        onCloseAutoFocus={(event) => {
                            event.preventDefault();
                            downloadButton.current?.focus();
                        }}>
                        <DialogHeader>
                            <DialogTitle>{t("SpaceContinue")}</DialogTitle>
                            <DialogDescription className="whitespace-pre-line">{spaceWarning}</DialogDescription>
                        </DialogHeader>
                        <DialogFooter>
                            <DialogClose asChild>
                                <Button variant="outline">{t("Cancel")}</Button>
                            </DialogClose>
                            <Button type="button" onClick={() => startDownload({...params, destination: directory})}>
                                {t("Continue")}
                            </Button>
                        </DialogFooter>
                    </DialogContent>
                </Dialog>
            </DialogContent>
        </Dialog>
    );
}
