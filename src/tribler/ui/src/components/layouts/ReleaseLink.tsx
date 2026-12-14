import {useTranslation} from "react-i18next";
import type {PortableUpdateStatus} from "@/models/portable-update.types";
import {releaseUrl} from "./watchUpdate";

export function ReleaseLink({version}: Pick<PortableUpdateStatus, "version">) {
    const {t} = useTranslation();

    return (
        <a
            className="inline-block underline underline-offset-2"
            href={releaseUrl(version)}
            target="_blank"
            rel="noopener noreferrer">
            {t("PortableReleaseLink")}
        </a>
    );
}
