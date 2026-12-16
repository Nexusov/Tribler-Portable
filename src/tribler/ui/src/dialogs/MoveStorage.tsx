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
import {PathInput} from "@/components/path-input";
import {useTranslation} from "react-i18next";
import {useState} from "react";
import toast from "react-hot-toast";
import {triblerService} from "@/services/tribler.service";
import {isErrorDict} from "@/services/reporting";
import {hasPlannedMove} from "@/pages/Downloads/move";
import type {MoveStorageProps} from "./types";

export default function MoveStorage({selection: {downloads, mode}, onClose, onRefresh}: MoveStorageProps) {
    const {t} = useTranslation();
    const after = mode === "after";
    const title = t(after ? "MoveAfterDownload" : "MoveNow");
    const locations = downloads.map((item) => (after ? item.completed_dir : item.destination));
    const [path, setPath] = useState(() => (new Set(locations).size === 1 ? locations[0] : ""));
    const canCancel = after && downloads.some(hasPlannedMove);
    const changed = locations.some((location) => location !== path);

    async function apply(target: string) {
        onClose();

        for (const [index, download] of downloads.entries()) {
            if (locations[index] === target || (!target && !hasPlannedMove(download))) {
                continue;
            }

            const {infohash, name} = download;
            const result = after
                ? await triblerService.scheduleMove({infohash, path: target})
                : await triblerService.moveDownload(infohash, target);

            if (result !== true) {
                const reason = result && isErrorDict(result) ? result.error.message : t("ToastErrorGenNetworkErr");
                toast.error([name, t("ToastErrorDownloadMove"), reason].join("\n"));
            }
        }

        onRefresh?.();
    }

    return (
        <Dialog open onOpenChange={onClose}>
            <DialogContent className="max-w-3xl">
                <DialogHeader>
                    <DialogTitle>{title}</DialogTitle>
                    <DialogDescription className="max-h-24 overflow-auto break-all">
                        {downloads.map(({name}) => name).join(", ")}
                    </DialogDescription>
                </DialogHeader>
                <PathInput label={title} path={path} onPathChange={setPath} />
                <DialogFooter className="gap-2">
                    {canCancel && (
                        <Button variant="outline" className="sm:mr-auto" onClick={() => apply("")}>
                            {t("CancelPlannedMove")}
                        </Button>
                    )}
                    <Button disabled={!path.trim() || !changed} onClick={() => apply(path)}>
                        {after ? t("Save") : t("ChangeStorageButton")}
                    </Button>
                    <DialogClose asChild>
                        <Button variant="outline">{t("Cancel")}</Button>
                    </DialogClose>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}
