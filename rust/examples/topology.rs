//! Two independent kernels drive two worlds. Counts and identities are local fixtures.

use ncp::topology::{Owner, Port, Receipt, Route, Stamp, Topology};
use sha2::{Digest, Sha256};
use std::sync::Arc;

fn eye() -> Port {
    Port {
        network: "vision".into(),
        population: "retina".into(),
        neuron: Some(7),
    }
}

fn arm() -> Port {
    Port {
        network: "motor".into(),
        population: "flexors".into(),
        neuron: None,
    }
}

fn response(stamp: &Stamp, value: u32) -> Arc<str> {
    let text = format!("{}:{}:{}:{value}", stamp.run, stamp.owner, stamp.tick);
    ncp::frame::hex(&Sha256::digest(text.as_bytes())).into()
}

fn kernel(offset: u32) -> Owner {
    Owner::new(format!("k{offset}"), move |stamp, _| {
        let count = stamp.tick as u32 + offset;
        Ok(Receipt {
            stamp: stamp.clone(),
            identity: response(stamp, count),
            counts: [(eye(), count), (arm(), 2 * count)].into(),
        })
    })
}

fn world(name: &str) -> Owner {
    Owner::new(name, |stamp, inputs| {
        // An order-sensitive reducer. Apply all parts in one simulator operation here.
        let command = inputs
            .iter()
            .enumerate()
            .map(|(i, item)| (i as u32 + 1) * item.count)
            .sum();
        Ok(Receipt {
            stamp: stamp.clone(),
            identity: response(stamp, command),
            counts: Default::default(),
        })
    })
}

fn simulation(workers: usize) -> Result<Topology, ncp::topology::Error> {
    let edge = |kernel: &str, port: Port, world: &str, part: &str| Route {
        kernel: kernel.into(),
        port,
        world: world.into(),
        part: part.into(),
    };
    let routes = vec![
        edge("k1", eye(), "east", "grip"),
        edge("k0", arm(), "west", "wrist"),
        edge("k0", eye(), "east", "grip"),
        edge("k1", arm(), "west", "elbow"),
        edge("k1", eye(), "west", "wrist"),
    ];
    Topology::new(
        "lab",
        1000,
        routes,
        vec![kernel(0), kernel(1)],
        vec![world("east"), world("west")],
        workers,
    )
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut graph = simulation(2)?;
    for tick in 1..=10 {
        let report = graph.step(tick)?;
        assert!(report.complete(), "{report:?}");
        print!("{tick}");
        for (outcome, direct) in
            report
                .outcomes
                .iter()
                .zip([tick, tick + 1, 3 * tick + 1, 9 * tick + 7])
        {
            let receipt = outcome.result.as_ref().unwrap().as_ref().unwrap();
            assert_eq!(
                receipt.identity,
                response(&outcome.stamp, direct.try_into()?)
            );
            print!(" {}", receipt.identity);
        }
        println!();
    }
    Ok(())
}
