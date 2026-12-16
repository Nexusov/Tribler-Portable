import {JSX, useState} from "react";
import {Button} from "./ui/button";
import {Input} from "./ui/input";
import {useTranslation} from "react-i18next";
import SelectRemotePath from "@/dialogs/SelectRemotePath";

interface PathInputProps {
    path?: string;
    label?: string;
    onPathChange?: (value: string) => void;
    onPathEdit?: (value: string) => void;
    directory?: boolean;
    className?: string;
    disabled?: boolean;
}

export function PathInput(props: PathInputProps & JSX.IntrinsicAttributes) {
    const {t} = useTranslation();
    const [openPathDialog, setOpenPathDialog] = useState<boolean>(false);

    return (
        <div className={`flex w-full ${props.className ?? ""}`}>
            <SelectRemotePath
                initialPath={props.path || ""}
                selectDir={props.directory !== false}
                open={openPathDialog}
                onOpenChange={setOpenPathDialog}
                onSelect={(path) => props.onPathChange?.(path)}
            />
            <Input
                aria-label={props.label}
                value={props.path || ""}
                disabled={props.disabled}
                onChange={(event) => {
                    const edit = props.onPathEdit ?? props.onPathChange;
                    edit?.(event.target.value);
                }}
            />
            <Button
                className="ml-1 whitespace-nowrap"
                variant="outline"
                type="button"
                disabled={props.disabled}
                onClick={() => {
                    setOpenPathDialog(true);
                }}>
                {t("Browse")}
            </Button>
        </div>
    );
}
