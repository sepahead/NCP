//! One client or owner for the local matched benchmark. No deployment API.
#![forbid(unsafe_code)]

mod graph;

use ncp::{
    AppError, Channel, ChannelError, Client, Contract, Handler, Invalid, Owner, Reply, Request,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::io::{self, Read, Write};
use std::net::{Ipv4Addr, TcpListener, TcpStream};
use std::time::Instant;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const BOUND: usize = 65_536;

fn contract() -> Result<Contract> {
    Ok(Contract::from_bytes(
        include_bytes!("../../world.json").to_vec(),
    )?)
}

struct World {
    tick: u64,
    state: u64,
    seed: u64,
    inputs: usize,
    outputs: u64,
}

impl World {
    fn new(job: &Value) -> Self {
        let seed = job["seed"].as_u64().expect("planned seed");
        Self {
            tick: 0,
            state: seed,
            seed,
            inputs: job["inputs"].as_u64().expect("input count") as usize,
            outputs: job["outputs"].as_u64().expect("output count"),
        }
    }

    fn check(&self, body: &Value) -> bool {
        body.as_array().is_some_and(|v| {
            v.len() == self.inputs + 1
                && v[0].as_u64() == Some(self.tick)
                && v[1..]
                    .iter()
                    .enumerate()
                    .all(|(i, x)| x.as_u64() == Some(self.seed + self.tick + i as u64))
        })
    }

    fn apply(&mut self, body: &Value) -> Value {
        let v = body.as_array().expect("validated input");
        self.state += v[1..]
            .iter()
            .map(|x| x.as_u64().expect("validated integer"))
            .sum::<u64>();
        let mut out = Vec::with_capacity(1 + self.outputs as usize);
        out.push(Value::from(self.tick));
        self.tick += 1;
        out.extend((1..=self.outputs).map(|i| Value::from(self.state + self.tick * i)));
        Value::Array(out)
    }

    fn step(&mut self, body: &Value) -> Result<Value> {
        if !self.check(body) {
            return Err("input mismatch".into());
        }
        Ok(self.apply(body))
    }
}

impl Handler for World {
    fn validate(&mut self, req: &Request<'_>) -> std::result::Result<(), Invalid> {
        if self.check(req.body) {
            Ok(())
        } else {
            Err(ncp::declined("input mismatch"))
        }
    }

    fn execute(&mut self, req: &Request<'_>) -> std::result::Result<Reply, AppError> {
        Ok(self.apply(req.body).into())
    }
}

fn seal(body: &Value) -> Result<Vec<u8>> {
    let mut bytes = serde_json::to_vec(body)?;
    bytes.extend_from_slice(&Sha256::digest(&bytes));
    Ok(bytes)
}

fn unseal(bytes: &[u8]) -> Result<Value> {
    let (body, digest) = bytes.split_at(bytes.len().checked_sub(32).ok_or("short message")?);
    if &Sha256::digest(body)[..] != digest {
        return Err("digest mismatch".into());
    }
    Ok(serde_json::from_slice(body)?)
}

fn send(sock: &mut TcpStream, bytes: &[u8]) -> Result<()> {
    let mut message = Vec::with_capacity(bytes.len() + 4);
    message.extend_from_slice(&u32::try_from(bytes.len())?.to_be_bytes());
    message.extend_from_slice(bytes);
    sock.write_all(&message)?;
    Ok(())
}

fn recv(sock: &mut TcpStream) -> Result<Vec<u8>> {
    let mut size = [0; 4];
    sock.read_exact(&mut size)?;
    let n = u32::from_be_bytes(size) as usize;
    if !(1..=BOUND).contains(&n) {
        return Err("message bound".into());
    }
    let mut bytes = vec![0; n];
    sock.read_exact(&mut bytes)?;
    Ok(bytes)
}

struct Adapter<F> {
    exchange: F,
    reply: Option<Vec<u8>>,
}

impl<F: FnMut(&[u8]) -> Result<Vec<u8>>> Channel for Adapter<F> {
    fn lossy(&self) -> bool {
        false
    }

    fn send(&mut self, bytes: &[u8]) -> io::Result<()> {
        self.reply = Some((self.exchange)(bytes).map_err(|e| io::Error::other(e.to_string()))?);
        Ok(())
    }

    fn receive(&mut self, bound: usize) -> std::result::Result<Vec<u8>, ChannelError> {
        let bytes = self
            .reply
            .take()
            .ok_or_else(|| ChannelError::Closed(io::Error::other("no reply")))?;
        let size = ncp::frame::remaining_length(&bytes, bound).map_err(ChannelError::BadFrame)?;
        if size + 12 != bytes.len() {
            return Err(ChannelError::Closed(io::Error::other("frame size")));
        }
        Ok(bytes)
    }
}

struct Fixture {
    pairs: Vec<(Value, Value)>,
    warmup: usize,
}

impl Fixture {
    fn measure(&mut self, mut step: impl FnMut(Value) -> Result<Value>) -> Result<Value> {
        let mut samples = Vec::with_capacity(self.pairs.len() - self.warmup);
        let mut observed = Vec::with_capacity(self.pairs.len());
        let mut begin = Instant::now();
        for (t, (request, expected)) in self.pairs.drain(..).enumerate() {
            if t == self.warmup {
                begin = Instant::now();
            }
            let start = Instant::now();
            let reply = step(request)?;
            if reply != expected {
                return Err(format!("reply mismatch at tick {t}").into());
            }
            let duration = start.elapsed().as_nanos() as u64;
            if t >= self.warmup {
                samples.push(duration);
            }
            observed.push(reply);
        }
        let elapsed = begin.elapsed().as_nanos() as u64;
        let mut digest = Sha256::new();
        for reply in &observed {
            for lane in reply.as_array().ok_or("invalid reply")? {
                digest.update(lane.as_u64().ok_or("invalid lane")?.to_le_bytes());
            }
        }
        Ok(
            json!({"samples_ns":samples, "elapsed_ns":elapsed,"checked":observed.len(), "digest":ncp::frame::hex(&digest.finalize())}),
        )
    }

    fn sdk(&mut self, channel: impl Channel) -> Result<Value> {
        let mut client = Client::new(channel, &contract()?).with_bound(BOUND);
        client.open()?;
        let result =
            self.measure(|body| Ok(client.call("step", body, &[])?.message["body"].take()))?;
        client.close()?;
        Ok(result)
    }

    fn run(
        &mut self,
        layer: &str,
        mut exchange: impl FnMut(&[u8]) -> Result<Vec<u8>>,
    ) -> Result<Value> {
        match layer {
            "sha" => self.measure(|body| unseal(&exchange(&seal(&body)?)?)),
            "sdk" => self.sdk(Adapter {
                exchange,
                reply: None,
            }),
            _ => Err("client layer".into()),
        }
    }
}

const WAIT: std::time::Duration = std::time::Duration::from_secs(10);

fn ice_server(job: &Value, service: &str) -> Result<()> {
    let mut world = World::new(job);
    if job["layer"] == "sha" {
        let calls =
            job["warmup"].as_u64().ok_or("warmup")? + job["calls"].as_u64().ok_or("calls")?;
        let server = ncp_iceoryx2::benchmark::bind(service, BOUND, WAIT)?;
        println!("{service}");
        server.serve(|bytes| {
            let reply = unseal(bytes)
                .and_then(|body| world.step(&body))
                .and_then(|body| seal(&body));
            Ok((
                reply.map_err(|e| io::Error::other(e.to_string()))?,
                world.tick == calls,
            ))
        })?;
    } else {
        let server = ncp_iceoryx2::Server::bind(service, BOUND, WAIT)?;
        let owner = Owner::new(contract()?, world).with_max_bound(BOUND);
        println!("{service}");
        if server.serve_one(owner)? != "closed" {
            return Err("incomplete opening".into());
        }
    }
    Ok(())
}

fn checked(fixture: &mut Fixture, mut world: World) -> Result<Value> {
    use ncp::calls::{CallStream, CheckedOwner, Limits};
    let contract = contract()?;
    let handler = CheckedOwner::new(
        move |req: &Request<'_>| {
            if !world.check(req.body) {
                return Err("input mismatch".into());
            }
            Ok(world.apply(req.body).into())
        },
        60_000,
    )?;
    let mut owner = Owner::new(contract.clone(), handler).with_max_bound(BOUND);
    let channel = Adapter {
        exchange: |bytes: &[u8]| -> Result<Vec<u8>> {
            Ok(owner.handle(bytes.to_vec())?.as_ref().clone())
        },
        reply: None,
    };
    let limits = Limits {
        lease_ms: 60_000,
        max_calls: 1,
        max_bytes: 1 << 20,
    };
    let mut stream = CallStream::open(channel, &contract, limits)?;
    let result = fixture.measure(|body| {
        let ticket = stream.queue().submit("step", body, &[])?;
        let got = stream.advance().ok_or("missing completion")?;
        if ticket != got.ticket {
            return Err("wrong ticket".into());
        }
        Ok(got.result?.message["body"].take())
    })?;
    stream.close()?;
    Ok(result)
}

fn server(job: &Value) -> Result<()> {
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?;
    println!("{}", listener.local_addr()?.port());
    let (mut sock, _) = listener.accept()?;
    sock.set_nodelay(true)?;
    let calls = job["warmup"].as_u64().ok_or("warmup")? + job["calls"].as_u64().ok_or("calls")?;
    let mut world = World::new(job);
    if job["layer"] == "sha" {
        for _ in 0..calls {
            let reply = world.step(&unseal(&recv(&mut sock)?)?)?;
            send(&mut sock, &seal(&reply)?)?;
        }
    } else {
        let mut owner = Owner::new(contract()?, world).with_max_bound(BOUND);
        for _ in 0..calls + 2 {
            let reply = owner.handle(recv(&mut sock)?)?;
            send(&mut sock, &reply)?;
        }
        if owner.handler().tick != calls {
            return Err("transition count".into());
        }
    }
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let job: Value = serde_json::from_str(&args[2])?;
    let layer = job["layer"].as_str().ok_or("layer")?;
    let carrier = job["carrier"].as_str().ok_or("carrier")?;
    if args[1] == "server" {
        if carrier == "iceoryx2" {
            return ice_server(&job, &args[3]);
        }
        if carrier != "tcp" {
            return Err("server carrier".into());
        }
        return server(&job);
    }
    let mut fixture = Fixture {
        pairs: serde_json::from_reader(io::stdin().lock())?,
        warmup: job["warmup"].as_u64().ok_or("warmup")? as usize,
    };
    if job["study"] == "graph" {
        println!("{}", graph::run(&mut fixture, &job)?);
        return Ok(());
    }
    let mut world = World::new(&job);
    let result = match (carrier, layer) {
        ("local", "direct") => fixture.measure(|body| world.step(&body))?,
        ("local", "sha") => fixture.run(layer, |data| seal(&world.step(&unseal(data)?)?))?,
        ("local", "sdk") => {
            let mut owner = Owner::new(contract()?, world).with_max_bound(BOUND);
            fixture.run(layer, |data| {
                Ok(owner.handle(data.to_vec())?.as_ref().clone())
            })?
        }
        ("local", "checked") => checked(&mut fixture, world)?,
        ("iceoryx2", "sdk") => fixture.sdk(ncp_iceoryx2::connect(&args[3], BOUND, WAIT)?)?,
        ("iceoryx2", "sha") => {
            let mut client = ncp_iceoryx2::benchmark::connect(&args[3], BOUND, WAIT)?;
            fixture.run(layer, |data| Ok(client.call(data)?))?
        }
        ("tcp", _) => {
            let mut sock = TcpStream::connect((Ipv4Addr::LOCALHOST, args[3].parse::<u16>()?))?;
            sock.set_nodelay(true)?;
            fixture.run(layer, |data| {
                send(&mut sock, data)?;
                recv(&mut sock)
            })?
        }
        _ => return Err("client carrier/layer".into()),
    };
    println!("{result}");
    Ok(())
}
