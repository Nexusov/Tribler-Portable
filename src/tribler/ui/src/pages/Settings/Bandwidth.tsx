import {Icons} from "@/components/icons";
import {Button} from "@/components/ui/button";
import {Input} from "@/components/ui/input";
import {Label} from "@/components/ui/label";
import {Slider} from "@/components/ui/slider";
import {Settings} from "@/models/settings.model";
import {useRef, useState} from "react";
import {useTranslation} from "react-i18next";
import {applyRateEdit} from "./rateLimits";
import type {AdvancedRateLimit, RateEdit, RateEditorProps, RatePoint} from "./types";
import {useSettings} from "./useSettings";
import {cn, formatBytes} from "@/lib/utils";

import {
    CartesianGrid,
    DefaultZIndexes,
    getRelativeCoordinate,
    Line,
    LineChart,
    ResponsiveContainer,
    Tooltip,
    usePlotArea,
    useXAxisInverseScale,
    useYAxisInverseScale,
    XAxis,
    YAxis,
    ZIndexLayer,
} from "recharts";

const DEFAULT_CHART_MAX = 100_000_000;

/**
 * For each half hour in the day (48 points for 24 hours), create a AdvancedRateLimit instance.
 * The "time" is in hours, starting at 00:00. Ex.: 1.5 is 01:30 AM.
 */
function initChartData() {
    return Array.from({length: 48}, (e, i) => {
        return {rate_up: null, rate_down: null, time: i / 2};
    });
}

function getRateLimitsFor(settings: Settings, hops: string) {
    let rateSettings = settings?.libtorrent?.advanced_rate_limits;
    if (rateSettings && hops in rateSettings) {
        let limits = new Array<AdvancedRateLimit>();
        (JSON.parse(rateSettings[hops]) as [number | null, number | null][]).forEach((limit, i) => {
            limits.push({rate_up: limit[0], rate_down: limit[1], time: i / 2});
        });
        if (limits.length == 48) return limits;
    }
    return initChartData();
}

function RateEditor({updateRates, flush}: RateEditorProps) {
    const previous = useRef<RatePoint | null>(null);
    const plot = usePlotArea();
    const timeAt = useXAxisInverseScale();
    const rateAt = useYAxisInverseScale();

    if (!plot || !timeAt || !rateAt) {
        return null;
    }

    const {x, y, width, height} = plot;

    const draw = (event: React.PointerEvent<SVGRectElement>) => {
        if (!event.currentTarget.hasPointerCapture(event.pointerId) || !event.buttons) {
            return;
        }

        const {relativeX, relativeY} = getRelativeCoordinate(event);

        if (relativeX < 0 || relativeY < 0 || relativeX > width || relativeY > height) {
            return;
        }

        const time = timeAt(x + relativeX);
        const rate = rateAt(y + relativeY);

        if (typeof time === "number" && typeof rate === "number") {
            const point = {time, value: event.buttons === 2 ? null : Math.max(1, Math.floor(rate))};
            updateRates({...point, previous: previous.current ?? undefined});
            previous.current = point;
        }
    };

    return (
        <rect
            x={x}
            y={y}
            width={width}
            height={height}
            fill="transparent"
            className="touch-none select-none"
            onPointerDown={(event) => {
                if (!event.isPrimary || (event.button !== 0 && event.button !== 2)) {
                    return;
                }

                event.currentTarget.setPointerCapture(event.pointerId);
                draw(event);
            }}
            onPointerMove={draw}
            onLostPointerCapture={() => {
                previous.current = null;
                flush();
            }}
            onContextMenu={(event) => event.preventDefault()}
        />
    );
}

export default function Bandwith() {
    const {t} = useTranslation();
    const {settings, setSettings, editSettings, flush} = useSettings();

    const [hops, setHops] = useState<number>(0);
    const data = settings && getRateLimitsFor(settings, String(hops));
    const maxRate = data?.reduce(
        (max, {rate_up, rate_down}) => Math.max(max, rate_up ?? 0, rate_down ?? 0),
        DEFAULT_CHART_MAX
    );
    const [uploadSelected, setUploadSelected] = useState<boolean>(true);

    const hopsTranslations = [t("Metadata"), t("ZeroHops"), t("OneHop"), t("TwoHops"), t("ThreeHops")];

    function updateRates(edit: RateEdit) {
        if (!settings || !data) {
            return;
        }

        const rates = applyRateEdit({schedule: data, upload: uploadSelected, ...edit});
        const update = edit.time === undefined ? setSettings : editSettings;

        update({
            ...settings,
            libtorrent: {
                ...settings.libtorrent,
                advanced_rate_limits: {
                    ...settings.libtorrent.advanced_rate_limits,
                    [hops]: JSON.stringify(rates),
                },
            },
        });
    }

    function toggleAdvancedSettings() {
        if (settings) {
            const mode = !settings.libtorrent.use_advanced_rate_limits;
            const limits = {...settings.libtorrent.advanced_rate_limits};

            if (mode) {
                // Older profiles can be missing a schedule, especially for three hops.
                for (const key of ["-1", "0", "1", "2", "3"]) {
                    limits[key] ??= JSON.stringify(initChartData().map(() => [null, null]));
                }
            }

            setSettings({
                ...settings,
                libtorrent: {
                    ...settings.libtorrent,
                    use_advanced_rate_limits: mode,
                    advanced_rate_limits: limits,
                },
            });
        }
    }

    return (
        <div onBlur={flush} className="p-6 w-full">
            <div
                id="accordion"
                className={cn("group", settings?.libtorrent.use_advanced_rate_limits && "renderadvanced")}>
                <div className="rounded-t-lg border group-[.renderadvanced]:border-[#c96155] group-[:not(.renderadvanced)]:border-[#62c955] group-[.renderadvanced]:bg-muted group-[.renderadvanced]:text-muted-foreground inset-shadow-xs group-[:not(.renderadvanced)]:inset-shadow-[#62c955]">
                    <h2>
                        <button
                            className="relative flex w-full items-center border-0 px-5 py-4 text-left transition [overflow-anchor:none]"
                            type="button"
                            onClick={toggleAdvancedSettings}>
                            <Icons.checkmark className="group-[.renderadvanced]:opacity-0 group-[:not(.renderadvanced)]:opacity-100 mr-4 transition-opacity duration-200 " />
                            <Icons.redcross className="group-[:not(.renderadvanced)]:opacity-0 group-[.renderadvanced]:opacity-100 absolute left-5 transition-opacity duration-200 " />
                            {t("SimpleSettings")}
                            <span className="-me-1 ms-auto h-5 w-5 shrink-0 rotate-[-180deg] transition-transform duration-200 ease-in-out group-[:not(.renderadvanced)]:me-0 group-[:not(.renderadvanced)]:rotate-0 motion-reduce:transition-none [&>svg]:h-6 [&>svg]:w-6">
                                <svg
                                    xmlns="http://www.w3.org/2000/svg"
                                    fill="none"
                                    viewBox="0 0 24 24"
                                    strokeWidth="1.5"
                                    stroke="currentColor">
                                    <path
                                        strokeLinecap="round"
                                        strokeLinejoin="round"
                                        d="M19.5 8.25l-7.5 7.5-7.5-7.5"
                                    />
                                </svg>
                            </span>
                        </button>
                    </h2>
                    <div
                        id="collapseOne"
                        className="!visible group-[.renderadvanced]:hidden border border-s-0 border-e-0 border-t-0 border-b-default">
                        <div className="grid grid-cols-3 gap-2 items-center p-4">
                            <Label htmlFor="max_upload_rate" className="whitespace-nowrap pr-5">
                                {t("UploadLimit")}
                            </Label>
                            <Input
                                type="number"
                                id="max_upload_rate"
                                value={settings?.libtorrent ? settings?.libtorrent?.max_upload_rate / 1024 : 0}
                                onChange={(event) => {
                                    if (settings) {
                                        editSettings({
                                            ...settings,
                                            libtorrent: {
                                                ...settings.libtorrent,
                                                max_upload_rate: Math.max(0, +event.target.value) * 1024,
                                            },
                                        });
                                    }
                                }}
                            />
                            <Label htmlFor="max_upload_rate" className="whitespace-nowrap pr-5">
                                {t("RateUnit")}
                            </Label>

                            <Label htmlFor="max_download_rate" className="whitespace-nowrap pr-5">
                                {t("DownloadLimit")}
                            </Label>
                            <Input
                                type="number"
                                id="max_download_rate"
                                value={settings?.libtorrent ? settings?.libtorrent?.max_download_rate / 1024 : 0}
                                onChange={(event) => {
                                    if (settings) {
                                        editSettings({
                                            ...settings,
                                            libtorrent: {
                                                ...settings.libtorrent,
                                                max_download_rate: Math.max(0, +event.target.value) * 1024,
                                            },
                                        });
                                    }
                                }}
                            />
                            <Label htmlFor="max_download_rate" className="whitespace-nowrap pr-5">
                                {t("RateUnit")}
                            </Label>
                            <p className="text-xs pt-2 pb-4 text-muted-foreground">{t("RateLimitNote")}</p>
                        </div>
                    </div>
                </div>

                <div className="border border-t-1  group-[.renderadvanced]:border-[#62c955] group-[:not(.renderadvanced)]:border-[#c96155] group-[:not(.renderadvanced)]:bg-muted group-[:not(.renderadvanced)]:text-muted-foreground inset-shadow-xs group-[.renderadvanced]:inset-shadow-[#62c955]">
                    <h2>
                        <button
                            className="relative flex w-full items-center border-0 px-5 py-4 text-left transition [overflow-anchor:none]"
                            type="button"
                            onClick={toggleAdvancedSettings}>
                            <Icons.checkmark className="group-[.renderadvanced]:opacity-100 group-[:not(.renderadvanced)]:opacity-0 mr-4 transition-opacity delay-100 duration-200 " />
                            <Icons.redcross className="group-[:not(.renderadvanced)]:opacity-100 group-[.renderadvanced]:opacity-0 absolute left-5 transition-opacity delay-100 duration-200 " />
                            {t("AdvancedSettings")}
                            <span className="-me-1 ms-auto h-5 w-5 shrink-0 rotate-[-180deg] transition-transform duration-200 ease-in-out group-[.renderadvanced]:me-0 group-[.renderadvanced]:rotate-0 motion-reduce:transition-none [&>svg]:h-6 [&>svg]:w-6 ">
                                <svg
                                    xmlns="http://www.w3.org/2000/svg"
                                    fill="none"
                                    viewBox="0 0 24 24"
                                    strokeWidth="1.5"
                                    stroke="currentColor">
                                    <path
                                        strokeLinecap="round"
                                        strokeLinejoin="round"
                                        d="M19.5 8.25l-7.5 7.5-7.5-7.5"
                                    />
                                </svg>
                            </span>
                        </button>
                    </h2>

                    <div id="collapseTwo" className="!visible group-[:not(.renderadvanced)]:hidden w-full p-[2px]">
                        <div className="flex flex-cols-4 p-4">
                            <label>{t("Hops")}:</label>
                            <Slider
                                value={[hops]}
                                min={-1}
                                max={3}
                                step={1}
                                className="w-40 ml-4"
                                onValueChange={(value) => {
                                    setHops(value[0]);
                                }}
                            />
                            <label className="ml-2">{hopsTranslations[hops + 1]}</label>
                            <div className="flex-auto"> </div>
                            <label className="group w-60 h-8 bg-muted relative rounded-full select-none cursor-pointer flex ring-2 ml-4">
                                <input
                                    type="checkbox"
                                    className="peer appearance-none hidden"
                                    onChange={(e) => {
                                        setUploadSelected(!e.target.checked);
                                    }}
                                />
                                <div className="w-30 h-8 bg-[#F86F00] rounded-full shadow-[#F86F00] transition-all absolute left-0 group-hover:shadow-md/20 peer-checked:left-30"></div>
                                <span className="transition relative w-30 h-8 flex items-center justify-center text-muted peer-checked:text-primary text-xs">
                                    {t("UploadRate")}
                                </span>
                                <span className="transition relative w-30 h-8 flex items-center justify-center text-primary peer-checked:text-muted text-xs">
                                    {t("DownloadRate")}
                                </span>
                            </label>
                        </div>

                        <div className="w-full grid place-items-center">
                            <ResponsiveContainer width="95%" aspect={3}>
                                <LineChart data={data} margin={{top: 20, right: 10, left: 10, bottom: 5}}>
                                    <XAxis
                                        dataKey="time"
                                        tickFormatter={(tick) =>
                                            `${Math.floor(tick)}:` + `${60 * (tick % 1)}`.padStart(2, "0")
                                        }
                                        tick={{fill: "rgb(from hsl(var(--foreground)) r g b)"}}
                                    />
                                    <YAxis
                                        allowDataOverflow
                                        domain={[0, maxRate ?? DEFAULT_CHART_MAX]}
                                        width="auto"
                                        tickFormatter={(tick) => `${formatBytes(tick)}/s`}
                                        tick={{fill: "rgb(from hsl(var(--foreground)) r g b)"}}
                                    />
                                    <Tooltip
                                        cursor={{stroke: "var(--color-border-2)"}}
                                        contentStyle={{
                                            backgroundColor: "rgb(from hsl(var(--popover)) r g b)",
                                            borderColor: "var(--color-border-2)",
                                            color: "rgb(from hsl(var(--foreground)) r g b)",
                                        }}
                                        labelFormatter={(tick) => {
                                            if (typeof tick !== "number") {
                                                return tick;
                                            }

                                            const hour = Math.floor(tick) % 12 || 12;
                                            const minutes = Number.isInteger(tick) ? "00" : "30";
                                            return `${hour}:${minutes} ${tick >= 12 ? "PM" : "AM"}`;
                                        }}
                                        formatter={(rate, lineName, props) => [
                                            typeof rate === "number" ? `${formatBytes(rate)}/s` : "∞",
                                            (props.dataKey == "rate_up" ? t("UploadRate") : t("DownloadRate")) + ": ",
                                        ]}
                                        separator=""
                                        filterNull={false}
                                    />
                                    <CartesianGrid />
                                    <Line
                                        type="monotone"
                                        isAnimationActive={false}
                                        dataKey={uploadSelected ? "rate_up" : "rate_down"}
                                        name="&infin;"
                                        stroke="#F86F00"
                                    />
                                    <Line
                                        type="monotone"
                                        isAnimationActive={false}
                                        dataKey={uploadSelected ? "rate_down" : "rate_up"}
                                        name="&infin;"
                                        stroke="rgb(from hsl(var(--muted-foreground)) r g b)"
                                        activeDot={false}
                                    />
                                    <ZIndexLayer zIndex={DefaultZIndexes.activeDot + 1}>
                                        <RateEditor updateRates={updateRates} flush={flush} />
                                    </ZIndexLayer>
                                </LineChart>
                            </ResponsiveContainer>
                        </div>

                        <div className="w-full flex flex-row flex-wrap justify-center">
                            <Button className="m-2" onClick={() => updateRates({value: 1})}>
                                MIN
                            </Button>
                            <Button className="m-2" onClick={() => updateRates({value: null})}>
                                MAX
                            </Button>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    );
}
