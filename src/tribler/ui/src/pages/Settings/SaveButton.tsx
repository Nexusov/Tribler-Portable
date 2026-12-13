import {Button} from "@/components/ui/button";
import {useState} from "react";
import toast from "react-hot-toast";
import {useTranslation} from "react-i18next";

interface SaveButtonProps {
    onClick: () => Promise<void>;
}

export default function SaveButton(props: SaveButtonProps) {
    const {t} = useTranslation();

    const [saving, setSaving] = useState(false);

    async function save() {
        setSaving(true);
        const id = toast.loading(t("SettingsSaving", "Saving…"));

        try {
            await props.onClick();
            toast.success(t("SettingsSaved", "Settings saved"), {id});
        } catch (error) {
            const message = error instanceof Error ? error.message : t("SettingsSaveFailed", "Could not save settings");
            toast.error(message, {id});
        } finally {
            setSaving(false);
        }
    }

    return (
        <Button type="button" className="mt-2" onClick={save} disabled={saving}>
            {t("Save")}
        </Button>
    );
}
