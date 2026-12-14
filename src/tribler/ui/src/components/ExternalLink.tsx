import type {PropsWithChildren} from "react";

export function ExternalLink({href, children}: PropsWithChildren<{href: string}>) {
    return (
        <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="underline underline-offset-2 hover:decoration-2 focus-visible:outline-offset-4">
            {children}
        </a>
    );
}
