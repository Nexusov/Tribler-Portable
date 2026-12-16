export type CompletionDefaults = {
    completed_dir: string;
    remembered_completed_dir?: string;
};

export type CompletionState = {
    enabled: boolean;
    path: string;
    remember: boolean;
    byDefault: boolean;
};

export type CompletionChange = {
    state: CompletionState;
    change: Partial<CompletionState>;
};

export type CompletionFolderProps = {
    defaults: CompletionDefaults;
    onDownloadPath?: (path: string | undefined) => void;
};

export type DownloadFocusOptions = {label: string; marker?: string | null};
