import type {Settings} from "@/models/settings.model";

function validAddress(address: string, ipv6: boolean) {
    if (!address) {
        return true;
    }

    if (!ipv6) {
        const octets = address.split(".");
        return octets.length === 4 && octets.every((value) => /^(0|[1-9]\d{0,2})$/.test(value) && Number(value) <= 255);
    }

    try {
        return /^[\da-f:.]+$/i.test(address) && new URL("http://[" + address + "]/").hostname.startsWith("[");
    } catch {
        return false;
    }
}

function validPort(value: number) {
    return Number.isInteger(value) && value >= 0 && value <= 65535;
}

export function validBindings(patch: Partial<Settings>, next: Settings): boolean {
    if (patch.api && !validPort(next.api.http_port)) {
        return false;
    }

    if (
        patch.ipv8?.interfaces?.some(
            ({interface: name, ip}) =>
                (name === "UDPIPv4" && !validAddress(ip, false)) || (name === "UDPIPv6" && !validAddress(ip, true))
        )
    ) {
        return false;
    }

    const updated = patch.libtorrent;
    const proxyPort = updated?.proxy_server?.split(":")[1];

    if (proxyPort && (!/^\d+$/.test(proxyPort) || !validPort(Number(proxyPort)))) {
        return false;
    }

    const bindingKeys = ["port", "port_v6", "listen_interface", "listen_interface_v6"];

    if (!updated || !bindingKeys.some((key) => key in updated)) {
        return true;
    }

    const {port, port_v6 = 0, listen_interface, listen_interface_v6 = ""} = next.libtorrent;
    return (
        validPort(port) &&
        validPort(port_v6) &&
        !!(listen_interface || listen_interface_v6) &&
        validAddress(listen_interface, false) &&
        validAddress(listen_interface_v6, true)
    );
}
