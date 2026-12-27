//! Paired with python/tests/test_round_receipts.py --projection. Only the example
//! controller uses stdin/stdout for barriers. The two SDKs speak NCP over loopback.

use ncp::binding::TcpChannel;
use ncp::client::Pending;
use ncp::rounds::{
    self,
    receipts::{self, Policy, Receipt, Ticket},
};
use ncp::{Array, Channel, ChannelError, Client, Contract, Dtype, Executed, Limits, Reply, Rounds};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{self, Write};
use std::sync::{mpsc, Arc, Mutex};
use std::time::Duration;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const WAIT: Duration = Duration::from_secs(10);

fn contract() -> Contract {
    Contract::from_bytes(include_bytes!("round_receipts.json").to_vec()).expect("example contract")
}

fn announce(value: impl std::fmt::Display) -> io::Result<()> {
    println!("{value}");
    io::stdout().flush()
}

fn line() -> io::Result<String> {
    let mut s = String::new();
    io::stdin().read_line(&mut s)?;
    Ok(s.trim().to_owned())
}

fn serve(fresh: bool) -> Result<()> {
    let (release, gate) = mpsc::channel();
    let gate = Mutex::new(gate);
    let seen = Arc::new(Mutex::new(Vec::new()));
    let calls = seen.clone();
    let world = Rounds::new(
        contract(),
        "step",
        vec!["a".into()],
        WAIT,
        rounds::with_frames(move |k, inputs| {
            let frame = &inputs[0].1;
            let idx = frame.message["body"]["cmd"]["ncp.array"]["att"]
                .as_u64()
                .ok_or("cmd")?;
            let command = frame.array_u32(idx as usize).ok_or("u32")?;
            let [word] = command.as_slice() else {
                return Err("u32[1]".into());
            };
            calls.lock().unwrap().push(*word);
            if k == 1 {
                announce("entered")?;
                gate.lock().unwrap().recv_timeout(WAIT)?;
            }
            if k == 3 {
                return Err("application failed after entry".into());
            }
            // Only the first original reply exceeds the small member's bound.
            let data = Array::from_u32(&[word.checked_add(1).ok_or("output exceeds u32")?]);
            let padding = if k == 1 {
                "x".repeat(70000)
            } else {
                String::new()
            };
            let body = json!({"value":data.reference(0),"pad":padding});
            Ok(HashMap::from([(
                "a".into(),
                Reply {
                    body,
                    arrays: vec![data],
                },
            )]))
        }),
    )?
    .with_receipts(Policy::new(1, 131072)?)?;
    // This disposable endpoint is only for member a. An application has to identify
    // the peer independently before assigning a particular member's endpoint.
    let mut server = ncp::serve_tcp(
        "127.0.0.1:0",
        false,
        move || world.owner_for("a").expect("configured a"),
        Limits::default(),
    )?;
    announce(server.address().parse::<std::net::SocketAddr>()?.port())?;
    if !fresh {
        assert_eq!(line()?, "release");
        release.send(())?;
        assert_eq!(line()?, "restart");
    } else {
        assert_eq!(line()?, "stop");
    }
    server.stop(WAIT);
    let starts = seen.lock().unwrap();
    if fresh {
        assert!(starts.is_empty());
    } else {
        assert_eq!(*starts, [7, 11, 13]);
    }
    Ok(())
}

struct Cut {
    stream: TcpChannel,
    discard: bool,
}
impl Channel for Cut {
    fn lossy(&self) -> bool {
        false
    }
    fn send(&mut self, bytes: &[u8]) -> io::Result<()> {
        self.stream.send(bytes)
    }
    fn receive(&mut self, bound: usize) -> std::result::Result<Vec<u8>, ChannelError> {
        let bytes = self.stream.receive(bound)?;
        if std::mem::take(&mut self.discard) {
            return Err(ChannelError::Closed(io::ErrorKind::UnexpectedEof.into()));
        }
        Ok(bytes)
    }
    fn close(&mut self) {
        self.stream.close();
    }
}
fn open(port: u16, bound: usize) -> Result<Client<Cut>> {
    let mut stream = ncp::connect_tcp(("127.0.0.1", port), false)?;
    stream.set_timeout(Some(WAIT));
    let mut c = Client::new(
        Cut {
            stream,
            discard: false,
        },
        &contract(),
    )
    .with_bound(bound)
    .with_features(receipts::features("a"));
    c.open()?;
    Ok(c)
}
fn send(c: &mut Client<Cut>, k: u64, word: u32) -> Result<(Pending, Ticket)> {
    let command = Array::from_u32(&[word]);
    Ok(receipts::start(
        c,
        "a",
        "step",
        k,
        json!({"cmd":command.reference(0)}),
        &[command],
    )?)
}
fn status(c: &mut Client<Cut>, t: &Ticket) -> Result<Value> {
    Ok(match receipts::lookup(c, t, false)? {
        Receipt::Unknown => json!("unknown"),
        Receipt::Pending => json!("pending"),
        Receipt::Committed { result: None, .. } => json!("committed"),
        _ => return Err("status query returned unsolicited data".into()),
    })
}
fn check(port: u16) -> Result<()> {
    let mut first = open(port, 65536)?;
    let mut reader = open(port, 262144)?;
    let absent = Ticket {
        contract: contract().identity().into(),
        history: rounds::report(&first)?.history,
        member: "a".into(),
        round: 1,
        request: "0".repeat(64),
    };
    let mut trace = json!({"before":status(&mut reader,&absent)?});
    first.channel_mut().discard = true;
    let (pending, ticket) = send(&mut first, 1, 7)?;
    assert_eq!(line()?, "entered");
    trace["during"] = status(&mut reader, &ticket)?;
    announce("release")?;
    assert_eq!(
        first.finish(pending).unwrap_err().executed(),
        Executed::Unknown
    );
    trace["after"] = status(&mut reader, &ticket)?;
    let Receipt::Committed {
        retained,
        result: Some(reply),
    } = receipts::lookup(&mut reader, &ticket, true)?
    else {
        return Err("lost result not recovered".into());
    };
    let idx = reply.body["value"]["ncp.array"]["att"]
        .as_u64()
        .ok_or("missing result")?;
    let data = reply.arrays.get(idx as usize).ok_or("missing bytes")?;
    assert_eq!(
        (data.dtype, data.shape.as_slice(), data.data.as_slice()),
        (Dtype::U32, &[1][..], &8u32.to_le_bytes()[..])
    );
    trace["retained"] = json!(retained);
    trace["wrong_id"] = status(&mut reader, &absent)?;
    // The failed original session's socket is still open when we replace it.
    let (next, second) = send(&mut reader, 2, 11)?;
    rounds::RoundRecord::of(&reader.finish(next)?, "a", Some(2))?;
    first.close()?;
    trace["after_next"] = status(&mut reader, &ticket)?;
    let (last, failed) = send(&mut reader, 3, 13)?;
    let err = reader.finish(last).unwrap_err();
    assert_eq!(
        (err.code(), err.executed()),
        (Some("owner_failure"), Executed::Unknown)
    );
    reader.close()?;
    let mut inspector = open(port, 262144)?;
    trace["after_failure"] = status(&mut inspector, &failed)?;
    trace["held_after_failure"] = status(&mut inspector, &second)?;
    inspector.close()?;
    announce("restart")?;
    let mut restarted = open(line()?.parse()?, 262144)?;
    assert_ne!(rounds::report(&restarted)?.history, second.history);
    trace["restarted"] = status(&mut restarted, &second)?;
    restarted.close()?;
    announce(trace)?;
    Ok(())
}
fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    match args.next().as_deref() {
        Some("serve") => {
            serve(false)?;
            serve(true)
        }
        Some("check") => check(args.next().ok_or("missing port")?.parse()?),
        _ => Err("expected serve or check PORT".into()),
    }
}
