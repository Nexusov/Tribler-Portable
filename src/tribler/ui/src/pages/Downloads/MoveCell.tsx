import {Portal} from "@radix-ui/react-tooltip";
import {ArrowRightLeft, Check, Clock3, HardDrive, TriangleAlert} from "lucide-react";
import {useTranslation} from "react-i18next";
import {Tooltip, TooltipContent, TooltipProvider, TooltipTrigger} from "@/components/ui/tooltip";
import {capitalize, cn, formatBytes, formatDateTime} from "@/lib/utils";
import {compactPath, moveDrive, moveLabel} from "./move";
import type {MoveProps} from "./types";

const moving = {icon: ArrowRightLeft, color: "bg-sky-100 text-sky-900 dark:bg-sky-950 dark:text-sky-200"};
const waiting = {icon: Clock3, color: "bg-amber-100 text-amber-950 dark:bg-amber-950 dark:text-amber-200"};
const unavailable = {...waiting, icon: HardDrive};
const failure = {icon: TriangleAlert, color: "bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200"};
const styles = {
    moving,
    queued: {...moving, icon: Clock3},
    unavailable,
    source_unavailable: unavailable,
    network: waiting,
    space: waiting,
    denied: failure,
    exists: failure,
    failed: failure,
    moved: {icon: Check, color: "bg-emerald-100 text-emerald-950 dark:bg-emerald-950 dark:text-emerald-200"},
};

export function MoveInfo({download, state}: MoveProps) {
    const {t} = useTranslation();
    const moved = state === "moved";
    const source = moved ? download.completion_move_source : download.destination;
    const target = moved ? download.destination : download.completion_move_target || download.completed_dir;

    return (
        <div className="space-y-1 break-all">
            <div className="font-medium">
                {t(state === "moving" ? "MoveInProgress" : moveLabel({state, download}), {
                    drive: moveDrive({state, download}),
                })}
            </div>
            {source && (
                <div>
                    {t("MoveFrom")} · {source}
                </div>
            )}
            {target && (
                <div>
                    {t("MoveTarget")} · {target}
                </div>
            )}
            {moved && (
                <div>
                    {t("MoveTime")} · {formatDateTime(download.completion_move_time)}
                </div>
            )}
            {download.completion_move_error && <div>{download.completion_move_error}</div>}
            {download.completion_move_shortfall > 0 && (
                <div>{t("MoveShortBy", {size: formatBytes(download.completion_move_shortfall)})}</div>
            )}
            {download.completion_move_retry_at > 0 && (
                <div>
                    {t("MoveRetryAt")} · {formatDateTime(download.completion_move_retry_at)}
                </div>
            )}
        </div>
    );
}

export function MoveCell({download, state}: MoveProps) {
    const {t} = useTranslation();
    const {icon: Icon, color} = styles[state];
    const moved = state === "moved";
    const target = download.completion_move_target || download.completed_dir;
    const label = moved
        ? capitalize(download.status.replaceAll("_", " ")) + " 100%"
        : t(moveLabel({state, download}), {path: compactPath(target), drive: moveDrive({state, download})});

    return (
        <TooltipProvider delayDuration={250}>
            <Tooltip>
                <TooltipTrigger asChild>
                    <span
                        tabIndex={0}
                        className={cn(
                            "relative flex w-max min-w-full max-w-[19rem] items-center justify-center gap-1.5 overflow-hidden rounded-sm px-2 py-0.5 focus-visible:ring-2 focus-visible:ring-ring",
                            color
                        )}>
                        <Icon
                            className={cn(
                                "size-3.5 shrink-0",
                                moved && "order-last text-emerald-700 dark:text-emerald-400"
                            )}
                            aria-hidden
                        />
                        <span className="truncate">{label}</span>
                        {moved && <span className="sr-only">{t("MoveSuccess")}</span>}
                        {state === "moving" && (
                            <span
                                role="progressbar"
                                aria-label={t("MoveInProgress")}
                                className="move-track absolute inset-x-0 bottom-0 h-0.5"
                            />
                        )}
                    </span>
                </TooltipTrigger>
                <Portal>
                    <TooltipContent className="max-w-[min(30rem,90vw)] px-3 py-2" collisionPadding={8}>
                        <MoveInfo download={download} state={state} />
                    </TooltipContent>
                </Portal>
            </Tooltip>
        </TooltipProvider>
    );
}
