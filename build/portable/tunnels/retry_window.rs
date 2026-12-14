use std::collections::HashMap;
use std::hash::Hash;
use std::time::{Duration, Instant};

// A fresh connection is needed to change the sender's MTU probes. Narrowing
// the advertised receive window cannot resize an already outstanding packet.
const RETRY_WINDOW: u32 = 1300;
const CLEAN_ACKS: u8 = 32;
const RETRY_TTL: Duration = Duration::from_secs(600);
const MAX_PEERS: usize = 1024;
const SYN: u8 = 0x41;
const STATE: u8 = 0x21;
const SELECTIVE_ACK: u8 = 1;

#[derive(Default)]
struct Path {
    gap: Option<(u16, Instant)>,
    window: Window,
}

#[derive(Default)]
enum Window {
    #[default]
    Normal,
    Trial { previous: Option<u16>, advances: u8 },
    Reopened,
    Fallback,
}

impl Window {
    fn retry(&mut self) {
        // A second unresolved gap after reopening suggests a real MTU limit.
        *self = match self {
            Self::Reopened | Self::Fallback => Self::Fallback,
            _ => Self::Trial { previous: None, advances: 0 },
        };
    }

    fn acknowledge(&mut self, ack: u16) {
        let Self::Trial { previous, advances } = self else {
            return;
        };
        let Some(last) = *previous else {
            *previous = Some(ack);
            return;
        };
        // uTP sequence numbers wrap. Duplicates and stale ACKs are not progress.
        if (ack.wrapping_sub(last) as i16) > 0 {
            *previous = Some(ack);
            *advances += 1;
            if *advances >= CLEAN_ACKS {
                *self = Self::Reopened;
            }
        }
    }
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
            let path = self.0.entry(peer.clone()).or_default();
            path.gap = Some((ack, Instant::now()));
            if let Window::Trial { previous, advances } = &mut path.window {
                *previous = Some(ack);
                *advances = 0;
            }
        }

        let Some(path) = self.0.get_mut(peer) else {
            return;
        };
        if packet[0] == SYN {
            if !path.gap.is_some_and(|(_, t)| t.elapsed() < RETRY_TTL) {
                self.0.remove(peer);
                return;
            }
            path.window.retry();
        } else if packet[0] == STATE && packet[1] == 0 {
            let ack = u16::from_be_bytes([packet[18], packet[19]]);
            if path.gap.is_some_and(|(prev, _)| ack != prev) {
                path.gap = None;
            }
            path.window.acknowledge(ack);
        }

        if matches!(path.window, Window::Trial { .. } | Window::Fallback) {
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
    fn count_only_clean_advances_across_sequence_wrap() {
        let mut paths = RetryWindows::new();
        paths.observe(&1, &mut packet(STATE, SELECTIVE_ACK, 1));
        paths.observe(&1, &mut packet(SYN, 0, 0));
        for seq in 2..20 {
            paths.observe(&1, &mut packet(STATE, 0, seq));
        }
        let mut loss = packet(STATE, SELECTIVE_ACK, 255);
        loss[18] = 255;
        paths.observe(&1, &mut loss);
        for seq in 0..CLEAN_ACKS - 1 {
            let mut ack = packet(STATE, 0, seq);
            paths.observe(&1, &mut ack);
            assert_eq!(ack[12..16], RETRY_WINDOW.to_be_bytes());
        }
        let mut open = packet(STATE, 0, CLEAN_ACKS - 1);
        paths.observe(&1, &mut open);
        assert_eq!(open, packet(STATE, 0, CLEAN_ACKS - 1));
    }

    #[test]
    fn reopen_after_forward_progress_but_keep_fallback_after_repeat_loss() {
        let mut paths = RetryWindows::new();
        paths.observe(&1, &mut packet(STATE, SELECTIVE_ACK, 1));
        paths.observe(&1, &mut packet(SYN, 0, 0));
        for _ in 0..64 {
            let mut duplicate = packet(STATE, 0, 2);
            paths.observe(&1, &mut duplicate);
            assert_eq!(duplicate[12..16], RETRY_WINDOW.to_be_bytes());
        }

        for seq in 3..=66 {
            paths.observe(&1, &mut packet(STATE, 0, seq));
        }
        let mut open = packet(STATE, 0, 67);
        paths.observe(&1, &mut open);
        assert_eq!(open, packet(STATE, 0, 67));

        paths.observe(&1, &mut packet(STATE, SELECTIVE_ACK, 67));
        paths.observe(&1, &mut packet(SYN, 0, 0));
        for seq in 68..=132 {
            let mut ack = packet(STATE, 0, seq);
            paths.observe(&1, &mut ack);
            assert_eq!(ack[12..16], RETRY_WINDOW.to_be_bytes());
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
