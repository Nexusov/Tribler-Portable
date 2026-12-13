import {useEffect, useRef} from "react";

export function useInterval(callback: () => unknown, delay: number, startNow = false) {
    const savedCallback = useRef(callback);

    useEffect(() => {
        savedCallback.current = callback;
    }, [callback]);

    useEffect(() => {
        let pending = false;
        let timer: number | undefined;

        async function tick() {
            if (document.hidden || pending) {
                return;
            }

            pending = true;
            try {
                await savedCallback.current();
            } finally {
                pending = false;
            }
        }

        function schedule(immediate: boolean) {
            window.clearInterval(timer);

            if (!document.hidden) {
                if (immediate) {
                    void tick();
                }

                timer = window.setInterval(tick, delay);
            }
        }

        const onVisibilityChange = () => schedule(true);
        schedule(startNow);
        document.addEventListener("visibilitychange", onVisibilityChange);
        return () => {
            window.clearInterval(timer);
            document.removeEventListener("visibilitychange", onVisibilityChange);
        };
    }, [delay, startNow]);
}
