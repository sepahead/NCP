//! Focused cross-check against the installed build of the local SDK. See ORACLE.md.
use std::io::{BufRead, BufReader, Write};
use std::path::Path;
use std::process::{Command, Stdio};

use ncp::client::{self, RequestOptions, TimeoutAction};
use ncp::frame::Verify;
use ncp::transcript::{self, RECEIVED, SENT};
use ncp::{encode, identity, messages, Contract, Executed, Tap, HANDSHAKE_BOUND};
use serde_json::json;

const SESSION: &str = "6f1c2e4a-9b3d-4c8e-a1f0-2d4b6c8e0a1b";
const OTHER: &str = "1b2c3d4e-5f60-4718-9a2b-3c4d5e6f7a8b";

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut oracle = Command::new(".lake/build/bin/ncp2-oracle")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let mut stdin = oracle.stdin.take().expect("piped input");
    let mut lines = BufReader::new(oracle.stdout.take().expect("piped output")).lines();
    let mut ask = |line: &str| {
        writeln!(stdin, "{line}").expect("write command");
        stdin.flush().expect("flush command");
        let reply = lines.next().expect("missing reply").expect("read reply");
        reply
            .split_ascii_whitespace()
            .map(str::to_owned)
            .collect::<Vec<_>>()
    };
    let contract = Contract::from_bytes(
        br#"{"ncp_contract":1,"application":"model","version":"1","operations":{"step":{}},"streams":{}}"#.to_vec(),
    )?;
    let initial = client::new_state(&contract, Some(SESSION.into()), HANDSHAKE_BOUND);
    let options = RequestOptions::default();
    let (opening, req) = client::request(&initial, "open", json!({}), &[], &options)?;
    let opened = encode(
        &json!({
            "ncp":2, "session":SESSION, "seq":0, "request":identity(&req), "outcome":"ok", "code":null,
            "body":{"application":contract.application(), "contract":contract.identity(),
                    "implementation":"test", "bound":65536, "nonce":format!("{:032x}",9)}
        }),
        &[],
    )?;
    let (live, reply) = client::receive(&opening, opened.clone(), false, Verify::Digest);
    assert!(matches!(reply, Some(Ok(_))));
    let (pending, frame) = client::request(&live, "step", json!(8), &[], &options)?;
    let kept = identity(&opened);
    let wrong = "0".repeat(64);
    for lossy in [false, true] {
        let start = |ask: &mut dyn FnMut(&str) -> Vec<String>| {
            assert_eq!(ask(&format!("creset {} 2", u8::from(lossy))), ["-"]);
            assert_eq!(ask("csend open 0")[0], "send");
            assert_eq!(ask("crecv 1 0 = ok - opened:65536:9")[0], "ran");
            ask("csend step 8")
        };
        let sent = start(&mut ask);
        let mut state = pending.clone();
        for attempt in 0..=2 {
            let (next, action) = client::time_out(&state, lossy, 2);
            let line = ask("ctimeout");
            match action.expect("pending call") {
                TimeoutAction::Resend(bytes) => {
                    assert!(lossy && attempt < 2);
                    assert_eq!(bytes, frame);
                    assert_eq!(line[0], "resend");
                    assert_eq!(line[6], sent[6]);
                    assert_eq!(
                        line[7],
                        next.pending.as_ref().expect("retry").sends.to_string()
                    );
                }
                TimeoutAction::Done(err) => {
                    assert_eq!(attempt, if lossy { 2 } else { 0 });
                    assert_eq!(err.executed(), Executed::Unknown);
                    assert_eq!(line[0], "unknown");
                    assert!(next.ended);
                    break;
                }
            }
            state = next;
        }
        for code in ["shutdown", "bad_frame", "other"] {
            for (chain, session, token) in [
                (Some((SESSION, kept.as_str())), "1", sent[2].as_str()),
                (Some((OTHER, kept.as_str())), "2", sent[2].as_str()),
                (Some((SESSION, wrong.as_str())), "1", "0"),
                (None, "-", "-"),
            ] {
                assert_eq!(start(&mut ask), sent);
                let notice = messages::nameless_response(code, None, chain);
                let (next, verdict) = client::receive(&pending, notice, lossy, Verify::Digest);
                let line = ask(&format!("cnameless {code} {session} {token}"));
                let expected = match verdict {
                    None => "idle",
                    Some(Err(e)) if e.executed() == Executed::No => "notRun",
                    Some(Err(e)) if e.executed() == Executed::Unknown => "unknown",
                    other => panic!("unexpected notice result {other:?}"),
                };
                assert_eq!(line[0], expected);
                assert_eq!(line[4], u8::from(next.ended).to_string());
            }
        }
    }
    let file = std::env::args_os()
        .nth(1)
        .expect("temporary transcript path");
    let path = Path::new(&file);
    for bad in [false, true] {
        let mut sender = live.clone();
        if bad {
            sender.ack = Some(wrong.clone());
        }
        let (waiting, step) = client::request(&sender, "step", json!(8), &[], &options)?;
        let answer = encode(
            &json!({
                "ncp":2, "session":SESSION, "seq":1, "request":identity(&step),
                "outcome":"declined", "code":"conflict", "body":{}
            }),
            &[],
        )?;
        let tap = Tap::create(path)?;
        for (request, response) in [(&req, &opened), (&step, &answer)] {
            tap.record(SENT, request)?;
            tap.record(RECEIVED, response)?;
        }
        tap.close()?;
        let report = transcript::verify(path, None)?;
        assert_eq!(report.ok(), !bad);
        let ack = if bad { "0" } else { "=" };
        let scan = ask(&format!("tscan 2 1 0 open - 0 1 0 = ok - opened:65536:9 2 1 1 step {ack} 8 1 1 = declined conflict detail"));
        assert_eq!(scan[0], if report.ok() { "last" } else { "invalid" });
        if !bad {
            let (after, result) = client::receive(&waiting, answer, false, Verify::Digest);
            assert!(matches!(result, Some(Err(ncp::Error::Declined { .. }))));
            assert_eq!(after.seq, 1);
            let named = ask("crecv 1 1 = declined conflict detail");
            assert_eq!(named[0], "notRun");
            assert_eq!(named[2], scan[2]);
        }
        std::fs::remove_file(path)?;
    }
    drop(stdin);
    assert!(oracle.wait()?.success());
    println!("Rust and Lean agree on 24 notices, retry and timeout paths, a decline and two transcript cases");
    Ok(())
}
