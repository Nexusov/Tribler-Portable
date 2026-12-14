import {Checkbox} from "@/components/ui/checkbox";
import {useTranslation} from "react-i18next";
import {useSettings} from "./useSettings";

export default function Debugging() {
    const {t} = useTranslation();
    const {settings, setSettings} = useSettings();

    return (
        <div className="p-6">
            <div className="flex items-center space-x-2 p-2">
                <Checkbox
                    checked={settings?.ui?.dev_mode === true}
                    onCheckedChange={(value) => {
                        if (settings) {
                            setSettings({
                                ...settings,
                                ui: {
                                    ...settings.ui,
                                    dev_mode: !!value,
                                },
                            });
                        }
                    }}
                    id="dev_mode"
                />
                <label
                    htmlFor="dev_mode"
                    className="text-sm font-medium leading-none peer-disabled:cursor-not-allowed peer-disabled:opacity-70">
                    {t("EnableDevMode")}
                </label>
            </div>
        </div>
    );
}
