import type {ScheduleEdit} from "./types";

export function applyRateEdit({schedule, upload, value, time, previous}: ScheduleEdit) {
    const first = time === undefined ? -Infinity : Math.min(previous?.time ?? time, time);
    const last = time === undefined ? Infinity : Math.max(previous?.time ?? time, time);

    return schedule.map(({rate_up, rate_down, time: slot}) => {
        if (slot < first || slot > last) {
            return [rate_up, rate_down];
        }

        // A fast drag can cross several half-hour slots between pointer events.
        let rate = value;

        if (time !== undefined && previous && previous.time !== time && previous.value !== null && value !== null) {
            const fraction = (slot - previous.time) / (time - previous.time);
            rate = Math.round(previous.value + fraction * (value - previous.value));
        }

        return upload ? [rate, rate_down] : [rate_up, rate];
    });
}
