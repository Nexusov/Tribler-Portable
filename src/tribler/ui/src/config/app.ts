interface AppConfig {
    name: string;
}

const tag = document.querySelector<HTMLMetaElement>('meta[name="portable-version"]')?.content;
export const portableVersion = tag?.startsWith("v") ? tag.slice(1) : "";
export const portablePlatform = document.querySelector<HTMLMetaElement>('meta[name="portable-platform"]')?.content;

export const appConfig: AppConfig = {
    name: "Tribler",
};
