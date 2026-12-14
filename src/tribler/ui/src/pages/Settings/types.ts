import type {Settings} from "@/models/settings.model";

export type RateEditorProps = {
    updateRates: (value: number | null, time: number) => void;
    flush: () => void;
};

export type AutosaveOptions = {
    initial: Settings;
    valid: (changes: Partial<Settings>, next: Settings) => boolean;
    persist: (changes: Partial<Settings>, next: Settings) => Promise<void>;
    failed: (error: unknown, previous: Settings) => void;
};

export type SettingsEditor = {
    settings: Settings | undefined;
    setSettings: (value: Settings) => void;
    editSettings: (value: Settings) => void;
    flush: () => void;
};
