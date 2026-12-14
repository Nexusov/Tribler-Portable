use std::net::{Ipv4Addr, SocketAddrV4};
use std::sync::Arc;

// Keep random selection unless one route has missed three ping intervals
// and the other has recently answered. Never move an established mapping.
pub fn responsive_route(now: u64, activity: [(u64, u64); 2]) -> Option<usize> {
    const RECENT: u64 = 10;
    const STALE: u64 = 23;
    let ages = activity.map(|(created, received)| now.saturating_sub(created.max(received)));
    (0..2).find(|&i| {
        let (created, received) = activity[i];
        received > created && ages[i] <= RECENT && ages[1 - i] >= STALE
    })
}

// Borrow unfragmented SOCKS5 IPv4 datagrams directly from the receive buffer.
pub fn ipv4_payload(buf: &mut [u8]) -> Option<(SocketAddrV4, &mut [u8])> {
    let [0, 0, 0, 1, a, b, c, d, high, low, payload @ ..] = buf else {
        return None;
    };
    let ip = Ipv4Addr::new(*a, *b, *c, *d);
    let port = u16::from_be_bytes([*high, *low]);
    Some((SocketAddrV4::new(ip, port), payload))
}

// A compare-and-swap returns the owner at the instant we attempted the claim.
pub fn claim_succeeded<T>(previous: &Option<Arc<T>>, socket: &Arc<T>) -> bool {
    previous.as_ref().is_none_or(|owner| Arc::ptr_eq(owner, socket))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn avoids_only_a_silent_route_with_a_responsive_alternative() {
        let silent = (10, 77);
        let recent = (10, 90);
        assert_eq!(responsive_route(100, [recent, silent]), Some(0));
        assert_eq!(responsive_route(100, [silent, recent]), Some(1));
        for pair in [
            [silent, silent], [recent, recent], [(95, 0), silent],
            [(95, 95), silent], [recent, (78, 0)], [silent, (10, 89)],
        ] {
            assert_eq!(responsive_route(100, pair), None);
        }
    }

    #[test]
    fn borrows_only_the_payload_and_decodes_network_byte_order() {
        let mut packet = [0, 0, 0, 1, 192, 0, 2, 1, 0x1a, 0xe1, 0x41, 0];
        let (address, data) = ipv4_payload(&mut packet).unwrap();
        assert_eq!(address, "192.0.2.1:6881".parse::<SocketAddrV4>().unwrap());
        assert_eq!(data, &[0x41, 0]);
        data[1] = 1;
        assert_eq!(packet[11], 1);
        assert!(ipv4_payload(&mut packet[..10]).unwrap().1.is_empty());
    }

    #[test]
    fn leaves_other_headers_to_the_regular_decoder() {
        let mut packet = [0, 0, 0, 1, 192, 0, 2, 1, 0, 0];
        for size in 0..packet.len() {
            assert!(ipv4_payload(&mut packet[..size]).is_none());
        }
        for (index, value) in [(0, 1), (1, 1), (2, 1), (3, 3), (3, 4), (3, 99)] {
            let mut other = packet;
            other[index] = value;
            assert!(ipv4_payload(&mut other).is_none());
        }
    }

    #[test]
    fn rejects_a_circuit_claimed_by_another_associate_after_selection() {
        let socket = Arc::new(1);
        assert!(claim_succeeded(&None, &socket));
        assert!(claim_succeeded(&Some(socket.clone()), &socket));
        assert!(!claim_succeeded(&Some(Arc::new(1)), &socket));
    }
}
