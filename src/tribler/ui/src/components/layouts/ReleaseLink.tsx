import {useTranslation} from "react-i18next";
import type {PortableUpdateStatus} from "@/models/portable-update.types";
import {ExternalLink} from "@/components/ExternalLink";
import {releaseUrl} from "@/config/project";

export function ReleaseLink({version}: Pick<PortableUpdateStatus, "version">) {
    const {t} = useTranslation();

    return <ExternalLink href={releaseUrl(version)}>{t("PortableReleaseLink")}</ExternalLink>;
}
