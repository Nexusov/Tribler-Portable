import {useSettings} from "./useSettings";
import {Slider} from "@/components/ui/slider";
import {Checkbox} from "@/components/ui/checkbox";
import {useTranslation} from "react-i18next";
import {portableVersion} from "@/config/app";
import {TorUpdateFiles} from "./TorUpdateFiles";

export default function Anonimity() {
    const {t} = useTranslation();
    const {settings, setSettings} = useSettings();
    const defaults = settings?.libtorrent.download_defaults;

    function hopsToString(hops: number | undefined) {
        switch (hops) {
            case 3: {
                return t("ThreeHops");
            }
            case 2: {
                return t("TwoHops");
            }
            default: {
                return t("OneHop");
            }
        }
    }

    return (
        <div className="p-6 w-full max-w-[700px]">
            <p>{t("HopInfo")}</p>
            <br />
            <p>
                {t("ForMoreInfoRead")}{" "}
                <a href="https://www.tribler.org/anonymity.html" className="font-semibold">
                    https://www.tribler.org/anonymity.html
                </a>
                .
            </p>
            <br />
            <div className="flex items-center py-4">
                <div className="whitespace-pre-line text-xs text-center px-2">{t("MinHops")}</div>
                <Slider
                    value={[settings?.libtorrent?.download_defaults?.number_hops ?? 1]}
                    min={1}
                    max={3}
                    step={1}
                    onValueChange={(value) => {
                        if (settings) {
                            setSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    download_defaults: {
                                        ...settings.libtorrent.download_defaults,
                                        number_hops: value[0],
                                    },
                                },
                            });
                        }
                    }}
                />
                <div className="whitespace-pre text-xs text-center px-2">{t("MaxHops")}</div>
            </div>
            <div className="flex justify-center w-full">
                <span className="text-xl text-muted-foreground font-bold">
                    {hopsToString(settings?.libtorrent?.download_defaults?.number_hops)}
                </span>
            </div>
            <br />
            <div className="mt-4 border-t pt-3">
                <div className="flex items-center gap-2">
                    <Checkbox
                        id="strict-anonymity"
                        aria-describedby="strict-help"
                        disabled={!settings}
                        checked={defaults?.strict_anonymity === true}
                        onCheckedChange={(checked) => {
                            if (!settings || !defaults) {
                                return;
                            }

                            const strict = checked === true;
                            setSettings({
                                ...settings,
                                libtorrent: {
                                    ...settings.libtorrent,
                                    download_defaults: {
                                        ...defaults,
                                        strict_anonymity: strict,
                                        anonymity_enabled: strict || defaults.anonymity_enabled,
                                        safeseeding_enabled: strict || defaults.safeseeding_enabled,
                                    },
                                },
                            });
                        }}
                    />
                    <label htmlFor="strict-anonymity" className="cursor-pointer py-3 text-sm font-medium">
                        {t("StrictAnonymity", "Require tunnels for all downloads")}
                    </label>
                </div>
                <p id="strict-help" className="mb-3 text-sm text-muted-foreground">
                    {t(
                        "StrictHelp",
                        "Blocks direct transfers and HTTP torrent imports. Direct tasks stay saved. Restart Tribler to apply."
                    )}
                </p>
            </div>
            {portableVersion && <TorUpdateFiles />}
        </div>
    );
}
