//! Functional graph checks. No time measurements: timeout guards only detect a stall.

use ncp::topology::{Contribution, Error, Failure, Owner, Port, Receipt, Route, Stamp, Topology};
use std::sync::{mpsc, Arc, Mutex};
use std::time::Duration;

fn port(neuron: Option<u32>) -> Port {
    Port {
        network: if neuron.is_some() { "second" } else { "net" }.into(),
        population: "out".into(),
        neuron,
    }
}

fn edge(i: usize, j: usize) -> Route {
    Route {
        kernel: format!("k{i}"),
        port: port(None),
        world: format!("w{j}"),
        part: "body.left".into(),
    }
}

fn reply(s: &Stamp, inputs: &[Contribution]) -> Receipt {
    Receipt {
        stamp: s.clone(),
        identity: "a".repeat(64).into(),
        counts: if inputs.is_empty() {
            [(port(None), 1)].into()
        } else {
            Default::default()
        },
    }
}

fn plain(name: &str) -> Owner {
    Owner::new(name, |s, batch| Ok(reply(s, batch)))
}

#[test]
fn every_route_and_step_matches_serial_reference() {
    for (n, m) in [(1, 1), (1, 4), (3, 1), (3, 4)] {
        let mut routes = Vec::new();
        for j in 0..m {
            for i in (0..n).rev() {
                routes.push(edge(i, j));
                routes.push(Route {
                    port: port(Some(0)),
                    part: "body.right".into(),
                    ..edge(i, j)
                });
                routes.push(Route {
                    part: "other.tail".into(),
                    ..edge(i, j)
                });
            }
        }
        for width in [1, 2, 5] {
            let calls = Arc::new(Mutex::new(Vec::new()));
            let kernels = (0..n)
                .map(|i| {
                    let calls = calls.clone();
                    Owner::new(format!("k{i}"), move |s, inputs| {
                        calls.lock().unwrap().push((s.tick, s.owner.clone()));
                        assert!(inputs.is_empty());
                        Ok(Receipt {
                            stamp: s.clone(),
                            identity: format!("{:064x}", s.tick * 10 + i as u64).into(),
                            counts: [
                                (port(Some(0)), 100 * s.tick as u32 + i as u32),
                                (port(None), i as u32),
                            ]
                            .into(),
                        })
                    })
                    .with_lag(3)
                })
                .collect();
            let worlds = (0..m)
                .map(|j| {
                    let calls = calls.clone();
                    let direct: Vec<_> = routes
                        .iter()
                        .filter(|r| r.world == format!("w{j}"))
                        .cloned()
                        .collect();
                    Owner::new(format!("w{j}"), move |s, inputs| {
                        calls.lock().unwrap().push((s.tick, s.owner.clone()));
                        assert_eq!(inputs.len(), direct.len());
                        for (item, expected) in inputs.iter().zip(&direct) {
                            assert_eq!(item.route.as_ref(), expected);
                            let i: u32 = expected.kernel[1..].parse().unwrap();
                            assert_eq!(
                                item.count,
                                if expected.port.neuron.is_none() {
                                    i
                                } else {
                                    100 * s.tick as u32 + i
                                }
                            );
                            assert_eq!(item.source.owner.as_ref(), expected.kernel);
                            assert_eq!(item.source.tick, s.tick);
                            assert_eq!(item.source.start_us(), (s.tick * 10).saturating_sub(13));
                            assert_eq!(item.source.end_us(), s.tick * 10 - 3);
                            assert_eq!(
                                item.identity.as_ref(),
                                format!("{:064x}", 10 * s.tick + u64::from(i))
                            );
                        }
                        Ok(reply(s, inputs))
                    })
                })
                .collect();
            let mut graph =
                Topology::new("run", 10, routes.clone(), kernels, worlds, width).unwrap();
            for tick in 1..=8 {
                let report = graph.step(tick).unwrap();
                assert!(report.complete(), "{report:?}");
                assert_eq!(report.outcomes.len(), n + m);
            }
            let mut recorded = calls.lock().unwrap();
            assert_eq!(recorded.len(), 8 * (n + m));
            recorded.sort();
            recorded.dedup();
            assert_eq!(recorded.len(), 8 * (n + m));
        }
    }
}

#[test]
fn second_source_releases_first_but_never_the_world() {
    // A rendezvous: k0 cannot finish until k1 reaches send. The world needs both.
    let (tx, rx) = mpsc::sync_channel(0);
    let trace = Arc::new(Mutex::new(Vec::new()));
    let (a, b, w) = (trace.clone(), trace.clone(), trace.clone());
    let first = Owner::new("k0", move |s, inputs| {
        rx.recv_timeout(Duration::from_secs(5)).unwrap();
        a.lock().unwrap().push("first");
        Ok(reply(s, inputs))
    });
    let second = Owner::new("k1", move |s, inputs| {
        b.lock().unwrap().push("second");
        tx.send(()).unwrap();
        Ok(reply(s, inputs))
    });
    let world = Owner::new("w0", move |s, inputs| {
        w.lock().unwrap().push("world");
        assert_eq!(inputs[0].source.owner.as_ref(), "k0");
        assert_eq!(inputs[1].source.owner.as_ref(), "k1");
        Ok(reply(s, inputs))
    });
    let mut graph = Topology::new(
        "run",
        10,
        vec![edge(0, 0), edge(1, 0)],
        vec![first, second],
        vec![world],
        2,
    )
    .unwrap();
    assert!(graph.step(1).unwrap().complete());
    assert_eq!(*trace.lock().unwrap(), ["second", "first", "world"]);
}

#[test]
fn wave_oracle_at_every_failure_position() {
    for width in 1..=3 {
        for failed in 0..9 {
            let calls = Arc::new(Mutex::new(Vec::new()));
            let make = |i, name| {
                let calls = calls.clone();
                Owner::new(name, move |s, inputs| {
                    calls.lock().unwrap().push(i);
                    if i == failed {
                        Err(Failure::Unknown)
                    } else {
                        Ok(reply(s, inputs))
                    }
                })
            };
            let kernels = (0..4).map(|i| make(i, format!("k{i}"))).collect();
            let worlds = (0..5).map(|j| make(4 + j, format!("w{j}"))).collect();
            let routes = (0..5).map(|j| edge(j % 4, j)).collect();
            let mut graph = Topology::new("run", 10, routes, kernels, worlds, width).unwrap();
            let report = graph.step(1).unwrap();
            let (start, end) = if failed < 4 { (0, 4) } else { (4, 9) };
            let limit = end.min(start + ((failed - start) / width + 1) * width);
            assert!(!report.complete());
            assert_eq!(report.outcomes.len(), 9);
            for (i, outcome) in report.outcomes.iter().enumerate() {
                if i == failed {
                    assert_eq!(outcome.result, Some(Err(Failure::Unknown)));
                } else if i < limit {
                    assert!(matches!(outcome.result, Some(Ok(_))));
                } else {
                    assert!(outcome.result.is_none());
                }
            }
            assert_eq!(graph.step(1), Err(Error::Fenced));
            assert_eq!(graph.step(2), Err(Error::Fenced));
            let mut actual = calls.lock().unwrap();
            actual.sort();
            assert_eq!(*actual, (0..limit).collect::<Vec<_>>());
        }
    }
}

#[test]
fn panic_and_malformed_receipts_block_dependents() {
    for fault in 0..10 {
        let kernel = Owner::new("k0", move |s, batch| {
            let mut bad = reply(s, batch);
            match fault {
                0 => panic!("after entry"),
                1 => bad.stamp.owner = "different".into(),
                2 => bad.stamp.tick += 1,
                3 => bad.stamp.run = "old".into(),
                4 => bad.stamp.tick_us += 1,
                5 => bad.stamp.lag_us += 1,
                6 => bad.identity = "bad".into(),
                7 => bad.counts.clear(),
                8 => return Err(Failure::NotStarted),
                _ => return Err(Failure::StartedWithoutOutput),
            }
            Ok(bad)
        });
        let mut graph = Topology::new(
            "run",
            10,
            vec![edge(0, 0)],
            vec![kernel],
            vec![plain("w0")],
            2,
        )
        .unwrap();
        let report = graph.step(1).unwrap();
        let expected = match fault {
            0 => Failure::Unknown,
            8 => Failure::NotStarted,
            9 => Failure::StartedWithoutOutput,
            _ => Failure::Invalid,
        };
        assert_eq!(report.outcomes[0].result, Some(Err(expected)));
        assert_eq!(report.outcomes[1].result, None);
        assert_eq!(graph.step(2), Err(Error::Fenced));
    }
}

#[test]
fn invalid_plans_and_ticks_never_start() {
    let build = |routes, kernel, workers| {
        Topology::new(
            "run",
            ncp::frame::MAX_INTEGER,
            routes,
            vec![kernel],
            vec![plain("w0")],
            workers,
        )
    };
    for width in [0, 65] {
        assert!(matches!(
            build(vec![edge(0, 0)], plain("k0"), width),
            Err(Error::Plan(_))
        ));
    }
    for routes in [vec![], vec![edge(1, 0)], vec![edge(0, 0), edge(0, 0)]] {
        assert!(matches!(build(routes, plain("k0"), 1), Err(Error::Plan(_))));
    }
    assert!(build(vec![edge(0, 0)], plain("w0"), 1).is_err());
    assert!(build(
        vec![edge(0, 0)],
        plain("k0").with_lag(ncp::frame::MAX_INTEGER),
        1
    )
    .is_err());
    let mut graph = build(vec![edge(0, 0)], plain("k0"), 1).unwrap();
    assert_eq!(graph.step(2), Err(Error::Tick));
    assert_eq!(graph.step(0), Err(Error::Tick));
    assert!(graph.step(1).unwrap().complete());
    assert_eq!(graph.step(1), Err(Error::Tick));
    assert_eq!(graph.step(2), Err(Error::Tick));
}

#[test]
fn thousands_of_neurons_share_one_kernel_call_and_one_world_call() {
    let routes = (0..4096)
        .map(|i| Route {
            port: port(Some(i)),
            ..edge(0, 0)
        })
        .collect();
    let kernel = Owner::new("k0", |s, batch| {
        let mut result = reply(s, batch);
        result.counts = (0..4096).rev().map(|i| (port(Some(i)), i)).collect();
        Ok(result)
    });
    let world = Owner::new("w0", |s, batch| {
        assert!(batch.iter().map(|item| item.count).eq(0..4096));
        Ok(reply(s, batch))
    });
    let mut graph = Topology::new("run", 10, routes, vec![kernel], vec![world], 2).unwrap();
    let report = graph.step(1).unwrap();
    assert_eq!(report.outcomes.len(), 2);
    assert!(report.complete());
}

#[test]
fn ncp_loss_after_start_fences_the_graph_without_redelivery() {
    use ncp::{
        AppError, Channel, ChannelError, Client, Contract, Executed, Handler, Invalid, Reply,
        Request,
    };
    use serde_json::json;

    struct Simulator(Arc<Mutex<Vec<String>>>);
    impl Handler for Simulator {
        fn validate(&mut self, _: &Request<'_>) -> Result<(), Invalid> {
            Ok(())
        }
        fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
            self.0.lock().unwrap().push(request.identity.into());
            Ok(request.body.clone().into())
        }
    }
    struct Link {
        peer: ncp::Owner<Simulator>,
        response: Option<Vec<u8>>,
        drop_next: bool,
    }
    impl Channel for Link {
        fn local(&self) -> bool {
            true
        }
        fn lossy(&self) -> bool {
            false
        }
        fn send(&mut self, bytes: &[u8]) -> std::io::Result<()> {
            let frame = self
                .peer
                .handle(bytes.to_vec())
                .map_err(std::io::Error::other)?;
            self.response = (!self.drop_next).then(|| frame.to_vec());
            self.drop_next = true;
            Ok(())
        }
        fn receive(&mut self, _: usize) -> Result<Vec<u8>, ChannelError> {
            self.response.take().ok_or(ChannelError::Timeout)
        }
    }
    let starts = Arc::new(Mutex::new(Vec::new()));
    let contract = Contract::from_bytes(br#"{"ncp_contract":1,"application":"lab","version":"1","operations":{"step":{}},"streams":{}}"#.to_vec()).unwrap();
    let link = Link {
        peer: ncp::Owner::new(contract.clone(), Simulator(starts.clone())),
        response: None,
        drop_next: false,
    };
    let mut client = Client::new(link, &contract);
    client.open().unwrap();
    let (tx, rx) = mpsc::channel();
    let kernel = Owner::new("k0", move |s, _| {
        let error = client
            .call("step", json!({"tick": s.tick}), &[])
            .unwrap_err();
        let verdict = error.executed();
        tx.send(error).unwrap();
        Err(verdict.into())
    });
    let mut graph = Topology::new(
        "run",
        10,
        vec![edge(0, 0)],
        vec![kernel],
        vec![plain("w0")],
        1,
    )
    .unwrap();
    let report = graph.step(1).unwrap();
    assert_eq!(report.outcomes[0].result, Some(Err(Failure::Unknown)));
    assert!(report.outcomes[1].result.is_none());
    assert_eq!(graph.step(1), Err(Error::Fenced));
    let ncp::Error::Ended {
        executed: Executed::Unknown,
        request: Some(request),
        ..
    } = rx.try_recv().unwrap()
    else {
        panic!("expected an uncertain request")
    };
    assert_eq!(*starts.lock().unwrap(), [request]);
    assert_eq!(Failure::from(Executed::No), Failure::NotStarted);
    assert_eq!(Failure::from(Executed::Yes), Failure::StartedWithoutOutput);
}
