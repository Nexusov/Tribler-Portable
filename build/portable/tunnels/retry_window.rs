use std::collections::HashMap;
use std::hash::Hash;
use std::time::{Duration, Instant};

// A fresh connection is needed to change the sender's MTU probes. Narrowing
// the advertised receive window cannot resize an already outstanding packet.
const RETRY_WINDOW: u32 = 1300;
const RETRY_TTL: Duration = Duration::from_secs(600);
const MAX_PEERS: usize = 1024;
const SYN: u8 = 0x41;
const STATE: u8 = 0x21;
const SELECTIVE_ACK: u8 = 1;

#[derive(Default)]
struct Path {
    gap: Option<(u16, Instant)>,
    limited: bool,
}

pub struct RetryWindows<A>(HashMap<A, Path>);

impl<A: Eq + Hash + Clone> RetryWindows<A> {
    pub fn new() -> Self {
        Self(HashMap::new())
    }

    pub fn observe(&mut self, peer: &A, packet: &mut [u8]) {
        if packet.len() < 20 || !matches!(packet[0], SYN | STATE | 0x01) {
            return;
        }
        // UDP tracker requests have an opaque connection ID and a fixed action at byte 8.
        if matches!(&packet[8..12], [0, 0, 0, 1..=3]) {
            return;
        }

        // Track only peers reporting gaps. Never retain socket addresses on disk.
        let selective_ack = packet[0] == STATE
            && packet[1] == SELECTIVE_ACK
            && packet.len() >= 23
            && packet[21] > 0
            && usize::from(packet[21]) <= packet.len() - 22;
        if selective_ack {
            if self.0.len() >= MAX_PEERS && !self.0.contains_key(peer) {
                self.0.retain(|_, p| p.gap.is_some_and(|(_, t)| t.elapsed() < RETRY_TTL));
                if self.0.len() >= MAX_PEERS {
                    return;
                }
            }
            let ack = u16::from_be_bytes([packet[18], packet[19]]);
            self.0.entry(peer.clone()).or_default().gap = Some((ack, Instant::now()));
        }

        let Some(path) = self.0.get_mut(peer) else {
            return;
        };
        if packet[0] == SYN {
            path.limited = path.gap.is_some_and(|(_, t)| t.elapsed() < RETRY_TTL);
            if !path.limited {
                self.0.remove(peer);
                return;
            }
        } else if packet[0] == STATE && packet[1] == 0 {
            let ack = u16::from_be_bytes([packet[18], packet[19]]);
            if path.gap.is_some_and(|(prev, _)| ack != prev) {
                path.gap = None;
            }
        }

        if path.limited {
            let window = u32::from_be_bytes(packet[12..16].try_into().unwrap());
            if window > RETRY_WINDOW {
                packet[12..16].copy_from_slice(&RETRY_WINDOW.to_be_bytes());
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn packet(kind: u8, extension: u8, ack: u8) -> [u8; 26] {
        let mut data = [0; 26];
        data[0] = kind;
        data[1] = extension;
        data[12..16].copy_from_slice(&65536u32.to_be_bytes());
        data[19] = ack;
        data[21] = 4;
        data
    }

    #[test]
    fn accept_variable_ack_masks_but_ignore_truncated_ones() {
        for size in [1u8, 2, 3, 4, 5, 6, 12] {
            let mut paths = RetryWindows::new();
            let mut sack = packet(STATE, SELECTIVE_ACK, 1).to_vec();
            sack[21] = size;
            sack.resize(22 + usize::from(size), 1);
            paths.observe(&1, &mut sack);
            paths.observe(&2, &mut sack[..22]);
            let mut syn = packet(SYN, 0, 0);
            paths.observe(&2, &mut syn);
            assert_eq!(syn, packet(SYN, 0, 0));
            paths.observe(&1, &mut syn);
            assert_eq!(syn[12..16], RETRY_WINDOW.to_be_bytes());
        }
    }

    #[test]
    fn only_limit_retries_with_unresolved_loss() {
        let mut paths = RetryWindows::new();
        let mut syn = packet(SYN, 0, 0);
        paths.observe(&1, &mut syn);
        paths.observe(&1, &mut packet(STATE, SELECTIVE_ACK, 1));
        paths.observe(&2, &mut syn);
        assert_eq!(syn, packet(SYN, 0, 0));
        paths.observe(&1, &mut syn);
        assert_eq!(syn[12..16], RETRY_WINDOW.to_be_bytes());
        let mut announce = packet(0x01, 0, 0);
        announce[11] = 1;
        let original = announce;
        paths.observe(&1, &mut announce);
        assert_eq!(announce, original);
        let mut zero = packet(STATE, 0, 2);
        zero[12..16].fill(0);
        paths.observe(&1, &mut zero);
        assert_eq!(zero[12..16], [0; 4]);
        let mut next = packet(SYN, 0, 0);
        paths.observe(&1, &mut next);
        assert_eq!(next, packet(SYN, 0, 0));
    }
}
