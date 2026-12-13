import toast from "react-hot-toast";
import {ColumnDef, Row} from "@tanstack/react-table";
import {FileTreeItem} from "@/models/file.model";
import {Download, StatusCode} from "@/models/download.model";
import {useCallback, useEffect, useId, useMemo, useRef, useState} from "react";
import {ErrorDict, isErrorDict} from "@/services/reporting";
import {triblerService} from "@/services/tribler.service";
import SimpleTable, {getHeader} from "@/components/ui/simple-table";
import {ChevronDown, ChevronRight, Pencil} from "lucide-react";
import {Button} from "@/components/ui/button";
import {Checkbox} from "@/components/ui/checkbox";
import {Input} from "@/components/ui/input";
import {filesToTree, formatBytes, getSelectedFilesFromTree} from "@/lib/utils";
import {useTranslation} from "react-i18next";

const priorities = [1, 2, 3, 4, 5, 6, 7];
const defaultPriority = 4;

export default function Files({download, style}: {download: Download; style?: React.CSSProperties}) {
    const {t} = useTranslation();
    const {infohash, name} = download;
    const [files, setFiles] = useState<FileTreeItem[]>([]);
    const latestRequest = useRef(0);
    const dialog = useRef<HTMLDialogElement>(null);
    const input = useRef<HTMLInputElement>(null);
    const renameTarget = useRef<FileTreeItem | null>(null);
    const titleId = useId();
    const [error, setError] = useState("");
    const [saving, setSaving] = useState(false);

    const refresh = useCallback(async () => {
        const request = ++latestRequest.current;
        const response = await triblerService.getDownloadFiles(infohash);

        if (request === latestRequest.current && response && !isErrorDict(response)) {
            setFiles(filesToTree(response, name, undefined, "/"));
        }
    }, [infohash, name]);

    useEffect(() => {
        if (!latestRequest.current || download.status_code === StatusCode.DOWNLOADING) {
            void refresh();
        }
    }, [download, refresh]);

    const finishEdit = useCallback(
        async (response: boolean | ErrorDict | undefined) => {
            if (response !== true) {
                toast.error(
                    isErrorDict(response) ? response.error.message : t("FileEditError", "Could not update the file.")
                );
            }

            await refresh();
        },
        [refresh, t]
    );

    const toggleSelection = useCallback(
        async (row: Row<FileTreeItem>) => {
            const root = row.getParentRows()[0] ?? row;
            const selected = new Set(getSelectedFilesFromTree(root.original));
            const include = row.original.included === false;

            for (const index of getSelectedFilesFromTree(row.original, !include)) {
                if (include) {
                    selected.add(index);
                } else {
                    selected.delete(index);
                }
            }

            await finishEdit(await triblerService.setDownloadFiles(infohash, [...selected]));
        },
        [infohash, finishEdit]
    );

    function openRename(file: FileTreeItem) {
        if (!input.current || !dialog.current) {
            return;
        }

        setError("");
        renameTarget.current = file;
        input.current.value = file.name;
        dialog.current.showModal();
        input.current.select();
    }

    async function rename(event: React.FormEvent) {
        event.preventDefault();
        const file = renameTarget.current;
        const nextName = input.current?.value;

        if (saving || !file || !nextName) {
            return;
        }

        if (file.name === nextName) {
            dialog.current?.close();
            return;
        }

        setSaving(true);
        const response = await triblerService.renameFile({infohash, index: file.index, name: nextName});
        setSaving(false);

        if (response !== true) {
            setError(isErrorDict(response) ? response.error.message : t("FileEditError", "Could not update the file."));
            input.current?.focus();
            return;
        }

        dialog.current?.close();
        await refresh();
    }

    const columns = useMemo<ColumnDef<FileTreeItem>[]>(
        () => [
            {
                header: getHeader("Path", true, true, true),
                accessorKey: "path",
                filterFn: (row, columnId, filterValue) => row.original.name.includes(filterValue),
                cell: ({row}) => {
                    const file = row.original;
                    const folder = !!file.subRows?.length;
                    return (
                        <div className="flex items-center text-start" style={{paddingLeft: `${row.depth * 2}rem`}}>
                            {folder && (
                                <button
                                    type="button"
                                    aria-expanded={row.getIsExpanded()}
                                    aria-label={file.name}
                                    onClick={row.getToggleExpandedHandler()}>
                                    {row.getIsExpanded() ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                                </button>
                            )}
                            <span className="break-all line-clamp-1" title={file.name}>
                                {file.name}
                            </span>
                            {!folder && (
                                <Button
                                    type="button"
                                    variant="ghost"
                                    size="icon"
                                    className="ml-1 size-6 shrink-0"
                                    aria-label={t("RenameFileLabel", {
                                        name: file.name,
                                        defaultValue: "Rename {{name}}",
                                    })}
                                    title={t("RenameFile", "Rename file")}
                                    onClick={() => openRename(file)}>
                                    <Pencil size={14} />
                                </Button>
                            )}
                        </div>
                    );
                },
            },
            {
                header: getHeader("Size"),
                accessorKey: "size",
                cell: ({row}) => (
                    <div className="flex items-center">
                        <Checkbox
                            className="mr-2"
                            aria-label={row.original.name}
                            checked={row.original.included}
                            onCheckedChange={() => toggleSelection(row)}
                        />
                        <span>{formatBytes(row.original.size)}</span>
                    </div>
                ),
            },
            {
                header: getHeader("Progress"),
                accessorKey: "progress",
                cell: ({row}) => <span>{((row.original.progress || 0) * 100).toFixed(1)}%</span>,
            },
            {
                header: getHeader(t("FilePriority", "Priority"), false),
                accessorKey: "priority",
                cell: ({row}) => {
                    const file = row.original;

                    if (file.subRows?.length || !file.included) {
                        return null;
                    }

                    return (
                        <select
                            className="rounded border bg-background px-2 py-1 text-sm"
                            aria-label={t("FilePriorityLabel", {
                                name: file.name,
                                defaultValue: "Priority for {{name}}",
                            })}
                            value={file.priority || defaultPriority}
                            onChange={async (event) => {
                                const priority = Number(event.currentTarget.value);
                                await finishEdit(
                                    await triblerService.setDownloadFilePriority({
                                        infohash,
                                        index: file.index,
                                        priority,
                                    })
                                );
                            }}>
                            {priorities.map((priority) => (
                                <option key={priority} value={priority}>
                                    {priority}
                                </option>
                            ))}
                        </select>
                    );
                },
            },
        ],
        [infohash, t, toggleSelection, finishEdit]
    );

    if (files.length === 0) {
        return <span className="flex pl-4 pt-2 text-muted-foreground">No files available</span>;
    }

    return (
        <>
            <SimpleTable
                data={files}
                style={style}
                columns={columns}
                expandable={true}
                storeSortingState="details-files-sorting"
            />
            <dialog
                ref={dialog}
                aria-labelledby={titleId}
                className="m-auto w-[min(26rem,92vw)] rounded-lg border bg-background p-5 text-foreground shadow-lg backdrop:bg-black/50">
                <form onSubmit={rename} className="space-y-4">
                    <h2 id={titleId} className="font-semibold">
                        {t("RenameFile", "Rename file")}
                    </h2>
                    <label className="block space-y-2 text-sm">
                        <span>{t("LocalFileName", "Local filename")}</span>
                        <Input ref={input} required maxLength={255} readOnly={saving} onChange={() => setError("")} />
                    </label>
                    {error && (
                        <p role="alert" className="text-sm text-destructive">
                            {error}
                        </p>
                    )}
                    <div className="flex justify-end gap-2">
                        <Button variant="outline" type="button" onClick={() => dialog.current?.close()}>
                            {t("Cancel")}
                        </Button>
                        <Button type="submit" disabled={saving}>
                            {t("Save")}
                        </Button>
                    </div>
                </form>
            </dialog>
        </>
    );
}
