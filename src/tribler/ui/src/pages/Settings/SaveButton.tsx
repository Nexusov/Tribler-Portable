import {Button} from "@/components/ui/button";
import toast from "react-hot-toast";
import {useTranslation} from "react-i18next";

interface SaveButtonProps {
    onClick: () => Promise<void>;
}

export default function SaveButton(props: SaveButtonProps) {
    const {t} = useTranslation();

    const save = () => {
        (async () => {
            toast.promise(props.onClick(), {
                loading: t("SettingsSaving", "Saving…"),
                success: t("SettingsSaved", "Settings saved"),
                error: (error) =>
                    error instanceof Error ? error.message : t("SettingsSaveFailed", "Could not save settings"),
            });
        })();
    };

    return (
        <>
            <Button type="submit" className="mt-2" onClick={save}>
                {t("Save")}
            </Button>
        </>
    );
}
