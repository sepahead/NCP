//! Typed Rounds over pipes. Run without arguments to serve one agent on stdin/stdout.
//! `--check PROGRAM [ARGS...]` instead starts a peer and checks its replies and receipts.

use ncp::{rounds, Array, Client, Contract, Reply, RoundRecord, Rounds};
use serde_json::{json, Map};
use std::collections::HashMap;
use std::process::Command;
use std::time::Duration;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let contract = Contract::from_bytes(br#"{"ncp_contract":1,"application":"world","version":"1","operations":{"step":{"ncp.schema":{"request":{"type":"object","properties":{"cmd":{"ncp.array":{"dtype":"u32","shape":[1]}}}}}}},"streams":{}}"#.to_vec())?;
    let mut args = std::env::args_os().skip(1);
    if let Some(mode) = args.next() {
        if mode != "--check" {
            return Err("expected --check PROGRAM [ARGS...]".into());
        }
        let mut peer = Command::new(args.next().ok_or("missing owner program")?);
        peer.args(args);
        let mut client =
            Client::new(ncp::spawn(peer)?, &contract).with_features(Map::from_iter([(
                rounds::FEATURE.into(),
                rounds::parameters(),
            )]));
        client.open()?;
        assert_eq!(rounds::report(&client)?.closed, 0);
        for (number, value) in [(1, 7), (2, 11)] {
            let cmd = Array::from_u32(&[value]);
            let body = json!({"ncp.round":{"agent":"a","round":number},"cmd":cmd.reference(0)});
            let pending = client.start("step", body, &[cmd])?;
            let identity = pending.identity.clone();
            let ok = client.finish(pending)?;
            let record = RoundRecord::of(&ok, "a", Some(number))?;
            assert_eq!(record.requests, [identity]);
            assert_eq!(ok.message["body"]["input"], record.requests[0]);
            assert_eq!(ok.message["body"]["value"], value);
            let echo = ok.message["body"]["echo"]["ncp.array"]["att"]
                .as_u64()
                .ok_or("missing echo")?;
            assert_eq!(ok.array_u32(echo as usize).as_deref(), Some(&[value][..]));
        }
        client.close()?;
        if !client
            .channel_mut()
            .exit_status()
            .is_some_and(|s| s.success())
        {
            return Err("owner did not exit successfully".into());
        }
        return Ok(());
    }

    let world = Rounds::new(
        contract,
        "step",
        vec!["a".into()],
        Duration::from_secs(5),
        rounds::with_frames(|_, inputs| {
            let mut results = HashMap::new();
            for (agent, frame) in inputs {
                let index = frame.message["body"]["cmd"]["ncp.array"]["att"]
                    .as_u64()
                    .ok_or("missing cmd")?;
                let words = frame
                    .array_u32(index as usize)
                    .ok_or("expected a u32 array")?;
                let [value] = words.as_slice() else {
                    return Err("expected one command word".into());
                };
                let echo = Array::from_u32(&words);
                results.insert(agent.clone(), Reply {
                    body: json!({"input":frame.identity, "value":value, "echo":echo.reference(0)}),
                    arrays: vec![echo],
                });
            }
            Ok(results)
        }),
    )?;
    if ncp::serve_stdio(&mut world.owner())? != "closed" {
        return Err("round session did not close normally".into());
    }
    Ok(())
}
