import type {DialogProps} from "@radix-ui/react-dialog";
import {useEffect, useRef, useState} from "react";
import {useTranslation} from "react-i18next";
import videojs from "video.js";
import "video.js/dist/video-js.css";
import {Check, ChevronsUpDown} from "lucide-react";
import {Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle} from "@/components/ui/dialog";
import {Popover, PopoverContent, PopoverTrigger} from "@/components/ui/popover";
import {Button} from "@/components/ui/button";
import {Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList} from "@/components/ui/command";
import {cn, getStreamableFiles} from "@/lib/utils";
import type {Download} from "@/models/download.model";
import type {File} from "@/models/file.model";
import {triblerService} from "@/services/tribler.service";
import {isErrorDict} from "@/services/reporting";

export interface VideoDialogProps extends DialogProps {
    download: Download | null;
}

export function VideoDialog({download, ...props}: VideoDialogProps) {
    const {t} = useTranslation();
    const [open, setOpen] = useState(false);
    const [files, setFiles] = useState<File[]>([]);
    const [selected, setSelected] = useState<File>();
    const [transcode, setTranscode] = useState(false);
    const [checking, setChecking] = useState(false);
    const [message, setMessage] = useState("");
    const infohash = download?.infohash;
    const base = `/api/downloads/${infohash}`;

    useEffect(() => {
        if (!infohash || !props.open) {
            return;
        }

        let active = true;
        triblerService.getDownloadFiles(infohash).then((response) => {
            if (!active) {
                return;
            }

            const videos = response && !isErrorDict(response) ? getStreamableFiles(response) : [];
            videos.sort((left, right) => left.name.localeCompare(right.name));
            setFiles(videos);
            setSelected(videos[0]);
            setTranscode(false);
        });

        return () => {
            active = false;
        };
    }, [infohash, props.open]);

    async function switchPlayback() {
        setMessage("");

        if (!selected || transcode) {
            setTranscode(false);
            return;
        }

        setChecking(true);
        try {
            const response = await fetch(`${base}/transcode/${selected.index}`, {method: "HEAD", cache: "no-store"});

            if (response.ok) {
                setTranscode(true);
            } else if (response.status === 503) {
                setMessage(
                    t(
                        "VideoNeedsFFmpeg",
                        "Place a trusted FFmpeg build in tools/ffmpeg.exe on Windows or tools/ffmpeg on Linux. On Linux, make the file executable."
                    )
                );
            } else {
                setMessage(t("VideoNeedsFile", "FFmpeg requires a complete local video file."));
            }
        } catch {
            setMessage(t("ToastErrorGenNetworkErr"));
        } finally {
            setChecking(false);
        }
    }

    return (
        <Dialog {...props}>
            <DialogContent className="max-h-[95vh] overflow-auto sm:max-w-6xl">
                <DialogHeader>
                    <DialogTitle>{t("Stream")}</DialogTitle>
                    <DialogDescription>
                        {transcode
                            ? t("VideoLive", "FFmpeg plays from the beginning without seeking.")
                            : t(
                                  "VideoHelp",
                                  "If direct playback fails, try FFmpeg after the video finishes downloading."
                              )}
                    </DialogDescription>
                </DialogHeader>
                <div className="flex min-w-0 flex-wrap gap-2">
                    <Popover open={open} onOpenChange={setOpen}>
                        <PopoverTrigger asChild>
                            <Button
                                disabled={checking || !files.length}
                                variant="outline"
                                role="combobox"
                                aria-expanded={open}
                                className="max-w-full justify-between">
                                <span className="truncate">
                                    {selected?.name ?? t("VideoSelect", "Select video file")}
                                </span>
                                <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
                            </Button>
                        </PopoverTrigger>
                        <PopoverContent className="w-[--radix-popover-trigger-width] p-0">
                            <Command>
                                <CommandInput placeholder={t("VideoSelect", "Select video file")} />
                                <CommandList>
                                    <CommandEmpty>{t("VideoEmpty", "No video files found.")}</CommandEmpty>
                                    <CommandGroup>
                                        {files.map((file) => (
                                            <CommandItem
                                                key={file.index}
                                                value={file.name}
                                                onSelect={() => {
                                                    setSelected(file);
                                                    setTranscode(false);
                                                    setMessage("");
                                                    setOpen(false);
                                                }}>
                                                <Check
                                                    className={cn(
                                                        "mr-2 h-4 w-4",
                                                        selected?.index === file.index ? "opacity-100" : "opacity-0"
                                                    )}
                                                />
                                                {file.name}
                                            </CommandItem>
                                        ))}
                                    </CommandGroup>
                                </CommandList>
                            </Command>
                        </PopoverContent>
                    </Popover>
                    <Button disabled={!selected || checking} type="button" onClick={switchPlayback}>
                        {transcode ? t("VideoDirect", "Play directly") : t("VideoFFmpeg", "Play with FFmpeg")}
                    </Button>
                </div>
                {message && (
                    <p role="alert" className="text-sm text-destructive">
                        {message}
                    </p>
                )}
                {props.open && selected && (
                    <VideoJS src={`${base}/${transcode ? "transcode" : "stream"}/${selected.index}`} />
                )}
            </DialogContent>
        </Dialog>
    );
}

export function VideoJS({src}: {src: string}) {
    const videoRef = useRef<HTMLDivElement>(null);

    useEffect(() => {
        const container = videoRef.current;

        if (!container) {
            return;
        }

        const element = document.createElement("video-js");
        element.classList.add("vjs-big-play-centered");
        container.appendChild(element);
        const player = videojs(element, {
            autoplay: "play",
            controls: true,
            responsive: true,
            fluid: true,
            experimentalSvgIcons: true,
            bigPlayButton: false,
            sources: [{src, type: "video/mp4"}],
        });

        return () => player.dispose();
    }, [src]);

    return <div data-vjs-player ref={videoRef} className="min-w-0" />;
}

export default VideoJS;
