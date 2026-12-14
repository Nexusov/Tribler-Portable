import type {Settings} from "@/models/settings.model";

export type AdvancedRateLimit = {
    rate_up: number | null;
    rate_down: number | null;
    time: number;
};

export type RatePoint = {
    time: number;
    value: number | null;
};

export type RateEdit = {
    value: number | null;
    time?: number;
    previous?: RatePoint;
};

export type ScheduleEdit = RateEdit & {
    schedule: AdvancedRateLimit[];
    upload: boolean;
};

export type RateEditorProps = {
    updateRates: (edit: RateEdit) => void;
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
