//! Local scheduling for coupled simulations, not a wire profile or a transaction.
//!
//! Give each independent mutable simulator exactly one [`Owner`]. Its adapter owns its state
//! exclusively, bounds its own waits, and checks the actual session, response and time window.
//! It must not wait for another callback in this graph. A scheduler cannot recognize hidden
//! aliases, fence other processes or undo a start. See the `topology` example.

use crate::frame::MAX_INTEGER;
use crate::messages::{is_identity_str, is_name};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fmt;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::sync::mpsc::{sync_channel, Receiver, SyncSender};
use std::sync::Arc;
use std::thread::{self, JoinHandle};

/// A named channel within a single kernel.
#[derive(Clone, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub struct Port {
    /// Network within the kernel.
    pub network: String,
    /// Population within the network.
    pub population: String,
    /// A single neuron, or `None` for the whole population.
    pub neuron: Option<u32>,
}

/// One edge. The order of the route list determines the order at each destination.
#[derive(Clone, Debug, Eq, Hash, PartialEq)]
pub struct Route {
    /// Source kernel owner.
    pub kernel: String,
    /// Channel to read.
    pub port: Port,
    /// Destination world owner.
    pub world: String,
    /// Part or whole body within the world.
    pub part: String,
}

/// Advance to `tick * tick_us`. Report counts for `(start_us(), end_us()]`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Stamp {
    /// Application run identity. Use a new identity for each new run.
    pub run: Arc<str>,
    /// Target tick, starting at one.
    pub tick: u64,
    /// Duration of a step in microseconds of simulated time.
    pub tick_us: u64,
    /// Unique owner in this run.
    pub owner: Arc<str>,
    /// Delay of the last complete observation in microseconds.
    pub lag_us: u64,
}

impl Stamp {
    /// Exclusive beginning of the completed window, in microseconds.
    pub fn start_us(&self) -> u64 {
        self.end_us().saturating_sub(self.tick_us)
    }

    /// Inclusive end of the completed window, in microseconds.
    pub fn end_us(&self) -> u64 {
        self.tick * self.tick_us - self.lag_us
    }
}

/// An adapter's checked result. Reject duplicate channels before constructing the map.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Receipt {
    /// Stamp of the response.
    pub stamp: Stamp,
    /// Response identity as 64 lowercase hexadecimal digits.
    pub identity: Arc<str>,
    /// One count for each routed port. Empty for worlds.
    pub counts: BTreeMap<Port, u32>,
}

/// A single routed count with the provenance of its source.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Contribution {
    /// Edge in the declared plan.
    pub route: Arc<Route>,
    /// Source owner's stamp, including its observation delay.
    pub source: Stamp,
    /// Source response identity.
    pub identity: Arc<str>,
    /// Number of events for this port in the completed window.
    pub count: u32,
}

/// Knowledge about the owner operation, not necessarily its physical effect.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Failure {
    /// The adapter has evidence that the operation did not start.
    NotStarted,
    /// The operation started but the result is unusable.
    StartedWithoutOutput,
    /// A start is possible. This includes a callback panic with unwinding enabled.
    Unknown,
    /// The response failed validation. Do not infer that the operation did not start.
    Invalid,
}

/// Translate one failed NCP call only if it is the sole operation that can advance this owner.
impl From<crate::Executed> for Failure {
    fn from(verdict: crate::Executed) -> Self {
        match verdict {
            crate::Executed::No => Self::NotStarted,
            crate::Executed::Yes => Self::StartedWithoutOutput,
            crate::Executed::Unknown => Self::Unknown,
        }
    }
}

/// Outcome for one owner in the plan.
#[derive(Debug, Eq, PartialEq)]
pub struct Outcome {
    /// Expected operation.
    pub stamp: Stamp,
    /// `None` only if this scheduler skipped the owner.
    pub result: Option<Result<Receipt, Failure>>,
}

/// All owners in registration order, kernels first. Partial results are evidence only.
#[derive(Debug, Eq, PartialEq)]
pub struct Report {
    /// Includes skipped owners and all peers of a failed owner in its wave.
    pub outcomes: Vec<Outcome>,
}

impl Report {
    /// Whether every adapter returned a usable receipt for this tick.
    pub fn complete(&self) -> bool {
        !self.outcomes.is_empty()
            && self
                .outcomes
                .iter()
                .all(|o| matches!(o.result, Some(Ok(_))))
    }
}

/// Rejections before a step. After dispatch, see [`Report`] instead.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    /// The plan does not define an ordered graph of independent owners.
    Plan(&'static str),
    /// A worker thread could not be started.
    Worker,
    /// The tick is not the next tick or would exhaust the clock.
    Tick,
    /// A previous step failed or was interrupted.
    Fenced,
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::Plan(detail) => detail,
            Self::Worker => "cannot start topology worker",
            Self::Tick => "unexpected tick or clock exhausted",
            Self::Fenced => "topology fenced",
        })
    }
}
impl std::error::Error for Error {}

type Advance = Box<dyn FnMut(&Stamp, &[Contribution]) -> Result<Receipt, Failure> + Send>;

/// One mutable simulator. Combine all networks or parts that share its state here.
pub struct Owner {
    name: String,
    lag_us: u64,
    advance: Advance,
}

impl fmt::Debug for Owner {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Owner")
            .field("name", &self.name)
            .field("lag_us", &self.lag_us)
            .finish_non_exhaustive()
    }
}

impl Owner {
    /// Register a callback. Kernels get no inputs. Worlds get their edges in declaration order.
    pub fn new(
        name: impl Into<String>,
        advance: impl FnMut(&Stamp, &[Contribution]) -> Result<Receipt, Failure> + Send + 'static,
    ) -> Self {
        Self {
            name: name.into(),
            lag_us: 0,
            advance: Box::new(advance),
        }
    }

    /// Declare a kernel's fixed delay, strictly less than one step.
    pub fn with_lag(mut self, lag_us: u64) -> Self {
        self.lag_us = lag_us;
        self
    }
}

struct Job {
    slot: usize,
    stamp: Stamp,
    inputs: Vec<Contribution>,
}

// Each lane owns a fixed subset of the callbacks for the life of the topology.
// Never issue more than one job per lane before collecting that wave's replies.
#[derive(Debug)]
struct Lane {
    tx: Option<SyncSender<Job>>,
    rx: Receiver<Result<Receipt, Failure>>,
    thread: Option<JoinHandle<()>>,
}

impl Lane {
    fn start(mut callbacks: Vec<Advance>) -> Result<Self, Error> {
        let (tx, jobs) = sync_channel::<Job>(1);
        let (results, rx) = sync_channel(1);
        let worker = thread::Builder::new()
            .name("ncp-topology".into())
            .spawn(move || {
                for job in jobs {
                    // Never reuse a callback after unwinding: Unknown fences the entire graph.
                    let result = catch_unwind(AssertUnwindSafe(|| {
                        callbacks[job.slot](&job.stamp, &job.inputs)
                    }))
                    .unwrap_or(Err(Failure::Unknown));
                    if results.send(result).is_err() {
                        break;
                    }
                }
            })
            .map_err(|_| Error::Worker)?;
        Ok(Self {
            tx: Some(tx),
            rx,
            thread: Some(worker),
        })
    }
}

impl Drop for Lane {
    fn drop(&mut self) {
        self.tx.take();
        if let Some(worker) = self.thread.take() {
            let _ = worker.join();
        }
    }
}

#[derive(Debug)]
struct Node {
    name: Arc<str>,
    lag_us: u64,
    slot: usize,
    ports: BTreeSet<Port>,
    inputs: Vec<(usize, Arc<Route>)>,
}

/// A fixed two-phase scheduler. Drop it to join the workers.
#[derive(Debug)]
pub struct Topology {
    run: Arc<str>,
    tick_us: u64,
    next: Option<u64>,
    kernels: usize,
    nodes: Vec<Node>,
    lanes: Vec<Lane>,
}

impl Topology {
    /// Validate the complete plan before starting workers. This calls no adapter.
    /// Use unique owner names and one to 64 workers. Names use NCP operation-name syntax.
    pub fn new(
        run: impl Into<Arc<str>>,
        tick_us: u64,
        routes: Vec<Route>,
        kernels: Vec<Owner>,
        worlds: Vec<Owner>,
        workers: usize,
    ) -> Result<Self, Error> {
        let run = run.into();
        if !(1..=256).contains(&run.len())
            || !(1..=MAX_INTEGER).contains(&tick_us)
            || !(1..=64).contains(&workers)
        {
            return Err(Error::Plan("invalid run, tick duration or worker count"));
        }
        if kernels.is_empty()
            || worlds.is_empty()
            || kernels.iter().any(|o| o.lag_us >= tick_us)
            || worlds.iter().any(|o| o.lag_us != 0)
        {
            return Err(Error::Plan("need kernels and worlds with valid delays"));
        }
        let split = kernels.len();
        let width = workers.min(split.max(worlds.len()));
        let mut callbacks: Vec<Vec<Advance>> = (0..width).map(|_| Vec::new()).collect();
        let mut nodes = Vec::new();
        let mut ids = HashMap::new();
        for phase in [kernels, worlds] {
            for (index, owner) in phase.into_iter().enumerate() {
                if !is_name(&owner.name) || ids.insert(owner.name.clone(), nodes.len()).is_some() {
                    return Err(Error::Plan("invalid or duplicate owner"));
                }
                let lane = &mut callbacks[index % width];
                nodes.push(Node {
                    name: owner.name.into(),
                    lag_us: owner.lag_us,
                    slot: lane.len(),
                    ports: BTreeSet::new(),
                    inputs: Vec::new(),
                });
                lane.push(owner.advance);
            }
        }
        let mut seen = HashSet::new();
        for route in routes {
            let (Some(&kernel), Some(&world)) = (ids.get(&route.kernel), ids.get(&route.world))
            else {
                return Err(Error::Plan("unknown route owner"));
            };
            let route = Arc::new(route);
            if kernel >= split
                || world < split
                || !is_name(&route.part)
                || !is_name(&route.port.network)
                || !is_name(&route.port.population)
                || !seen.insert(route.clone())
            {
                return Err(Error::Plan("invalid or duplicate route"));
            }
            nodes[kernel].ports.insert(route.port.clone());
            nodes[world].inputs.push((kernel, route));
        }
        if nodes
            .iter()
            .any(|n| n.ports.is_empty() && n.inputs.is_empty())
        {
            return Err(Error::Plan("each registered owner needs a route"));
        }
        let lanes = callbacks
            .into_iter()
            .map(Lane::start)
            .collect::<Result<_, _>>()?;
        Ok(Self {
            run,
            tick_us,
            next: Some(1),
            kernels: split,
            nodes,
            lanes,
        })
    }

    /// Run one tick in registration-order waves. Wait for every peer in each wave.
    /// Any failure skips all later waves and permanently fences this scheduler.
    pub fn step(&mut self, tick: u64) -> Result<Report, Error> {
        if self.next.ok_or(Error::Fenced)? != tick || tick > MAX_INTEGER / self.tick_us {
            return Err(Error::Tick);
        }
        self.next = None;
        let mut outcomes = self
            .nodes
            .iter()
            .map(|node| Outcome {
                stamp: Stamp {
                    run: self.run.clone(),
                    owner: node.name.clone(),
                    tick,
                    tick_us: self.tick_us,
                    lag_us: node.lag_us,
                },
                result: None,
            })
            .collect::<Vec<_>>();
        let width = self.lanes.len();
        for phase in [0..self.kernels, self.kernels..self.nodes.len()] {
            for first in phase.clone().step_by(width) {
                let end = phase.end.min(first + width);
                for (i, lane) in (first..end).zip(&self.lanes) {
                    let node = &self.nodes[i];
                    let inputs = node
                        .inputs
                        .iter()
                        .map(|(kernel, route)| {
                            // A world wave cannot start until all kernel receipts and ports passed.
                            let Some(Ok(source)) = &outcomes[*kernel].result else {
                                unreachable!()
                            };
                            Contribution {
                                route: route.clone(),
                                source: source.stamp.clone(),
                                identity: source.identity.clone(),
                                count: source.counts[&route.port],
                            }
                        })
                        .collect();
                    let job = Job {
                        slot: node.slot,
                        stamp: outcomes[i].stamp.clone(),
                        inputs,
                    };
                    if lane.tx.as_ref().is_none_or(|tx| tx.send(job).is_err()) {
                        outcomes[i].result = Some(Err(Failure::NotStarted));
                    }
                }
                let mut failed = false;
                for (i, lane) in (first..end).zip(&self.lanes) {
                    let outcome = &mut outcomes[i];
                    let result = outcome
                        .result
                        .take()
                        .unwrap_or_else(|| lane.rx.recv().unwrap_or(Err(Failure::Unknown)));
                    let checked = result.and_then(|receipt| {
                        if receipt.stamp == outcome.stamp
                            && is_identity_str(&receipt.identity)
                            && receipt.counts.keys().eq(&self.nodes[i].ports)
                        {
                            Ok(receipt)
                        } else {
                            Err(Failure::Invalid)
                        }
                    });
                    failed |= checked.is_err();
                    outcome.result = Some(checked);
                }
                if failed {
                    return Ok(Report { outcomes });
                }
            }
        }
        self.next = Some(tick + 1);
        Ok(Report { outcomes })
    }
}
