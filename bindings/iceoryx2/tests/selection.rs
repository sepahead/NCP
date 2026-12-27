//! Eligibility is a trusted deployment input, not endpoint discovery.

use ncp::{Channel, Contract, Key, HANDSHAKE_BOUND as CAP, MAX_BOUND};
use ncp_iceoryx2::selection::{Protection::*, Requirements, Route, Transport::*};
use std::io;

const LOCAL: Requirements<'_> = Requirements {
    same_host: true,
    bound: CAP,
    credential: Some("pair"),
};
const SHM: Route<'_> = Route {
    transport: Iceoryx2,
    offered: true,
    available: true,
    capacity: CAP,
    protection: PrivateLocal,
    credential: Some("pair"),
};

fn contract() -> Contract {
    Contract::from_bytes(
        br#"{"ncp_contract":1,"application":"link","version":"1","operations":{},"streams":{}}"#
            .to_vec(),
    )
    .unwrap()
}

#[test]
fn only_explicit_protection_and_locality_combinations_qualify() {
    for same_host in [false, true] {
        for transport in [Iceoryx2, Pipe, Unix, LoopbackTcp, TlsTcp, Zenoh] {
            for protection in [PrivateLocal, MutualTls, MutualTlsAcl] {
                let allowed = matches!(
                    (same_host, transport, protection),
                    (true, Iceoryx2 | Pipe | Unix | LoopbackTcp, PrivateLocal)
                        | (_, TlsTcp, MutualTls)
                        | (_, Zenoh, MutualTlsAcl)
                );
                let policy = Requirements { same_host, ..LOCAL };
                let route = Route {
                    transport,
                    protection,
                    ..SHM
                };
                assert_eq!(
                    policy.select(&[route]),
                    allowed.then_some(0),
                    "{policy:?} {route:?}"
                );
            }
        }
    }
}

#[test]
fn fallback_skips_only_ineligible_offers_and_cannot_downgrade() {
    let zenoh = Route {
        transport: Zenoh,
        protection: MutualTlsAcl,
        ..SHM
    };
    for route in [
        Route {
            offered: false,
            ..SHM
        },
        Route {
            available: false,
            ..SHM
        },
        Route {
            credential: None,
            ..SHM
        },
        Route {
            credential: Some("other"),
            ..SHM
        },
        Route {
            capacity: MAX_BOUND + 1,
            ..SHM
        },
        Route {
            capacity: CAP - 1,
            ..SHM
        },
    ] {
        assert_eq!(LOCAL.select(&[route]), None);
        assert_eq!(LOCAL.select(&[route, zenoh]), Some(1));
    }
    for bound in [0, CAP - 1, MAX_BOUND + 1] {
        assert_eq!(Requirements { bound, ..LOCAL }.select(&[SHM]), None);
    }
    assert_eq!(
        Requirements {
            credential: Some(""),
            ..LOCAL
        }
        .select(&[Route {
            credential: Some(""),
            ..SHM
        }]),
        None
    );
    assert_eq!(LOCAL.select(&[SHM, zenoh]), Some(0));
    assert_eq!(LOCAL.select(&[zenoh, SHM]), Some(0));
    assert_eq!(LOCAL.select(&[]), None);
}

#[test]
fn credentials_are_required_before_connect_and_setup_failure_never_calls_a_second_factory() {
    let mut attempts = Vec::new();
    let mut fail = |index| -> io::Result<ncp::MemoryChannel> {
        attempts.push(index);
        Err(io::ErrorKind::ConnectionRefused.into())
    };
    let missing = LOCAL
        .prepare(&[SHM], &contract(), None, &mut fail)
        .unwrap_err();
    assert_eq!(missing.kind(), io::ErrorKind::InvalidInput);
    let error = LOCAL
        .prepare(
            &[SHM, SHM],
            &contract(),
            Some(Key::new(vec![7; 32]).unwrap()),
            &mut fail,
        )
        .unwrap_err();
    assert_eq!(error.kind(), io::ErrorKind::ConnectionRefused);
    assert_eq!(attempts, [0]);
}

#[cfg(unix)]
#[test]
fn preflight_falls_back_to_a_real_authenticated_unix_exchange() {
    use ncp::{AppError, Handler, Invalid, Owner, Reply, Request};
    struct Ping;
    impl Handler for Ping {
        fn validate(&mut self, _: &Request<'_>) -> Result<(), Invalid> {
            unreachable!()
        }
        fn execute(&mut self, _: &Request<'_>) -> Result<Reply, AppError> {
            unreachable!()
        }
    }
    let routes = [
        Route {
            available: false,
            ..SHM
        },
        Route {
            transport: Unix,
            ..SHM
        },
    ];
    let (a, b) = std::os::unix::net::UnixStream::pair().unwrap();
    let key = Key::new(vec![9; 32]).unwrap();
    let mut owner = Owner::new(contract(), Ping).with_key(key.clone());
    let worker =
        std::thread::spawn(move || ncp::serve(&mut owner, &mut ncp::unix_channel(b).unwrap()));
    let mut client = LOCAL
        .prepare(
            &routes,
            &contract(),
            Some(key),
            |index| -> io::Result<Box<dyn Channel>> {
                assert_eq!(index, 1);
                let mut channel = ncp::unix_channel(a)?;
                channel.set_timeout(Some(std::time::Duration::from_secs(3)));
                Ok(Box::new(channel))
            },
        )
        .unwrap();
    assert!(!client.opened());
    assert!(!client.channel_mut().local());
    assert_eq!(client.channel_mut().index(), 1);
    client.open().unwrap();
    assert_eq!(client.bound(), CAP);
    client.ping().unwrap();
    client.close().unwrap();
    assert_eq!(worker.join().unwrap().unwrap(), "closed");
}

#[test]
fn selected_lossy_channel_times_out_after_one_send_without_switching() {
    // A policy fixture, not Zenoh traffic. No endpoints are contacted.
    struct Lost<'a>(&'a mut usize);
    impl Channel for Lost<'_> {
        fn lossy(&self) -> bool {
            true
        }
        fn send(&mut self, _: &[u8]) -> io::Result<()> {
            *self.0 += 1;
            Ok(())
        }
        fn receive(&mut self, _: usize) -> Result<Vec<u8>, ncp::ChannelError> {
            Err(ncp::ChannelError::Timeout)
        }
    }
    let routes = [
        Route {
            transport: Zenoh,
            protection: MutualTlsAcl,
            ..SHM
        },
        SHM,
    ];
    let mut sends = 0;
    {
        let mut client = LOCAL
            .prepare(
                &routes,
                &contract(),
                Some(Key::new(vec![10; 32]).unwrap()),
                |i| {
                    assert_eq!(i, 0);
                    Ok(Lost(&mut sends))
                },
            )
            .unwrap();
        let error = client.open().unwrap_err();
        assert_eq!(error.code(), Some("local.timeout"));
        assert_eq!(error.executed(), ncp::Executed::Unknown);
        assert!(client.ended());
    }
    assert_eq!(sends, 1);
}
