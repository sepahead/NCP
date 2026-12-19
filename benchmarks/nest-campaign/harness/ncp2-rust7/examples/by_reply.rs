//! Save each reply separately, including empty arrays. Content protocol 6.
//! Arguments: SPEC_JSON OUT CONTRACT OWNER [ARG...]. Run in a new directory.
#![forbid(unsafe_code)]

use ncp::{Client, Contract, Decoded};
use serde_json::{json, Value};
use std::fs::File;
use std::io::{BufWriter, Write};
use std::process::Command;

const COLUMNS: [(&str, &str, usize); 6] = [
    ("senders", "u32", 4),
    ("steps", "i64", 8),
    ("offsets", "f64", 8),
    ("vm_senders", "u32", 4),
    ("vm_steps", "i64", 8),
    ("vm_values", "f64", 8),
];

fn column<'a>(reply: &'a Decoded, name: &str, dtype: &str, size: usize) -> &'a [u8] {
    let descriptor = &reply.message["body"][name]["ncp.array"];
    assert_eq!(descriptor["dtype"].as_str(), Some(dtype));
    let shape = descriptor["shape"].as_array().expect("shape");
    assert_eq!(shape.len(), 1);
    let count = usize::try_from(shape[0].as_u64().expect("length")).expect("count");
    let index = usize::try_from(descriptor["att"].as_u64().expect("index")).expect("index");
    let bytes = reply.array_bytes(index).expect("attachment");
    assert_eq!(count.checked_mul(size), Some(bytes.len()));
    bytes
}

fn main() -> std::io::Result<()> {
    let args: Vec<String> = std::env::args().collect();
    let spec: Value = serde_json::from_str(&args[1]).expect("spec");
    let interval = spec["delta_ms"].as_u64().expect("interval");
    assert!(matches!(interval, 1 | 5));
    let mut output = BufWriter::new(File::create_new(&args[2])?);
    let contract = Contract::from_bytes(std::fs::read(&args[3])?).expect("contract");
    let mut cmd = Command::new(&args[4]);
    cmd.args(&args[5..]);
    let channel = ncp::spawn(cmd).expect("spawn");
    let mut client = Client::new(channel, &contract);
    client.open().expect("open");
    let prepared = client.call("prepare", spec, &[]).expect("prepare");
    assert_eq!(prepared.message["body"], json!({"first": 1}));
    let mut totals = [0_usize; 2];
    let steps = 2000 / interval;
    for _ in 0..steps {
        let reply = client.call("step", json!({}), &[]).expect("step");
        assert_eq!(reply.message["body"].as_object().expect("body").len(), 6);
        for (i, (name, dtype, size)) in COLUMNS.iter().copied().enumerate() {
            let bytes = column(&reply, name, dtype, size);
            let count = bytes.len() / size;
            if i % 3 == 0 {
                totals[i / 3] += count;
            }
            output.write_all(&u32::try_from(count).expect("count").to_le_bytes())?;
            output.write_all(bytes)?;
        }
    }
    let finished = client.call("finish", json!({}), &[]).expect("finish");
    assert_eq!(
        finished.message["body"],
        json!({"spikes": totals[0], "vm": totals[1]})
    );
    client.close().expect("close");
    let status = match client.channel_mut().exit_status() {
        Some(status) => status,
        None => client.channel_mut().child().wait()?,
    };
    assert!(status.success(), "owner failed: {status}");
    output.flush()?;
    println!(
        "{}",
        json!({"replies":steps, "spikes":totals[0], "vm":totals[1]})
    );
    Ok(())
}
