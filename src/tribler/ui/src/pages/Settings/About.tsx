import {Trans, useTranslation} from "react-i18next";
import {ExternalLink} from "@/components/ExternalLink";
import {authorProfile, forkAuthor, libtorrentVersion, portableRepository, triblerRepository} from "@/config/project";

export default function About() {
    const {t} = useTranslation();

    return (
        <section className="max-w-xl space-y-4 p-6">
            <h2 className="font-semibold">Tribler Portable</h2>
            <p>
                <Trans
                    i18nKey="PortableAbout.intro"
                    components={{project: <ExternalLink href="https://www.tribler.org/" />}}
                />
            </p>
            <p>{t("PortableAbout.features")}</p>
            <p>{t("PortableAbout.network", {libtorrentVersion})}</p>
            <ul className="space-y-2">
                <li>
                    <ExternalLink href={portableRepository}>{t("PortableAbout.fork")}</ExternalLink>
                </li>
                <li>
                    <ExternalLink href={triblerRepository}>{t("PortableAbout.upstream")}</ExternalLink>
                </li>
            </ul>
            <p className="border-t pt-4 text-sm">
                {t("PortableAbout.author")} - <ExternalLink href={authorProfile}>{forkAuthor}</ExternalLink>
            </p>
        </section>
    );
}
