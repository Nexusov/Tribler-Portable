import {useTranslation} from "react-i18next";
import {formatBytes} from "@/lib/utils";
import {hasMoveShortfall, spaceRows} from "./space";
import type {SpaceEstimate} from "./types";

const headers = ["SpacePlan", "SpaceFree", "SpacePlanned", "SpaceAvailable", "SpaceRequired", "SpaceShort"];

function amount(bytes?: number) {
    return bytes === undefined ? "—" : formatBytes(bytes);
}

export function SpaceTable(props: SpaceEstimate) {
    const {t} = useTranslation();
    const rows = spaceRows(props);

    if (!hasMoveShortfall(rows)) {
        const unavailable = rows.find(({disk}) => !disk);

        if (!unavailable) {
            return null;
        }

        return (
            <p className="text-sm text-red-700 dark:text-red-400">
                {t(unavailable.label)} · {t("SpaceUnavailable")}
            </p>
        );
    }

    return (
        <div className="min-w-0 space-y-1 text-xs">
            <div className="overflow-x-auto rounded-md border">
                <table className="w-full text-right tabular-nums">
                    <caption className="sr-only">{t("SpacePlan")}</caption>
                    <thead className="bg-muted text-muted-foreground">
                        <tr>
                            {headers.map((header) => (
                                <th key={header} scope="col" className="px-2 py-1.5 font-medium first:text-left">
                                    {t(header)}
                                </th>
                            ))}
                        </tr>
                    </thead>
                    <tbody>
                        {rows.map(({label, disk, available, short}) => (
                            <tr key={label} className="border-t [&>*]:px-2 [&>*]:py-1.5 [&>td]:whitespace-nowrap">
                                <th scope="row" className="text-left font-medium">
                                    {t(label)}
                                </th>
                                {disk ? (
                                    <>
                                        <td>{amount(disk.free)}</td>
                                        <td>{amount(disk.planned)}</td>
                                        <td>{amount(available)}</td>
                                        <td>{amount(props.required)}</td>
                                        <td className={short ? "font-semibold text-red-700 dark:text-red-400" : ""}>
                                            {short === 0 ? "—" : amount(short)}
                                        </td>
                                    </>
                                ) : (
                                    <td colSpan={5} className="text-left text-red-700 dark:text-red-400">
                                        {t("SpaceUnavailable")}
                                    </td>
                                )}
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
            {props.plan.incomplete && <p className="text-muted-foreground">{t("SpaceUnknown")}</p>}
        </div>
    );
}
