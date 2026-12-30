# Which module owns a simulation step?

Give each mutable simulation kernel or world **one writer**. A neuron, an output port and a connection are not writers. If two clients can advance the same world, give them one coordinator. Opening two sessions does not by itself make the writes safe.

Start with one client, a channel, a contract and an owner. Add a component only for a decision the application needs. The [wire specification](../spec/NCP-2.md) defines the exchange. The SDKs provide additional tools. The application still owns the model, the units, the route and the decision to release output.

<a href="diagrams/ncp2-modules-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-modules-dark.svg">
  <img src="diagrams/ncp2-modules-light.svg" width="100%" alt="Two separate NEST kernels supply a host. It checks both observations, combines them in route order and steps two CREBAIN worlds. A required failure stops further dispatch. Observers are separate.">
</picture>
</a>

## Follow one tick

The [two-world example](https://github.com/sepahead/crebain/blob/89ef72fe93ef155a39794dee6f580e0a23848308/integrations/ncp2-routes/examples/many-to-many.json) names three networks, two NEST kernels and three simulated drones. It uses no device driver. The `wrist`, `elbow` and `lift` labels select acceleration axes, not articulated joints.

1. **Observe.** At the end of the first 20 ms step, use only the complete interval `(0, 19 ms]`. The remaining millisecond is not a zero count. Check the sender, the tick and the response identity. The second interval is `(19, 39 ms]`.
2. **Distribute.** Use one drive response for both worlds. Keep the same identity with each contribution. Do not step the source again for a second destination.
3. **Combine.** At the east wrist, apply the brake population, drive neuron 0 and drive neuron 1 in that order. Clip after each addition. A different reduction order can change the request, even with the same counts. Worker completion order is not the reduction order.
4. **Advance.** Only after all required observations pass, give each world one combined vector. The world checks the state it answers. Publish feedback to the next tick only after all required owners have returned usable results.
5. **Stop on uncertainty.** A failed wave stops later waves. A peer in the same wave may already have changed its state. Keep its evidence. Do not repeat the action in a new opening without reconciliation.

For one network and one robot, keep the same rules and omit the scheduler if there is only one sequential path. For multiple sources, keep a single writer for the target even when several inputs reach the same part. A thread-bound kernel can run in its own service process, with calls from the worker pool. The caller must prevent aliases of the same underlying mutable state. The scheduler cannot detect them.

The [NEST examples](NCP-2-NEST.md) separate scheduler workers from NEST threads. They show how to keep precise times and where to put an electrical synapse. Two cells in different NEST threads can still share one solver and one writer.

## Add only what you need

| Decision | Component and owner | Failure boundary |
| --- | --- | --- |
| Which bytes and types are valid? | Both SDKs: `frame`, `messages`, `contract`. The application supplies the contract. | A descriptor is not the array. Check the frame, bounds and actual attachment bytes before use. |
| Did the owner admit this request? | `client` keeps one outstanding request. `owner` serializes admission, the callback and retention for that opening. | Repeat only the exact bytes on a retrying link within the live opening. If a result cannot be kept after entry, the owner cannot issue a decline. |
| Which route may carry a request? | `binding` supplies local channels and sockets. [Zenoh](../bindings/zenoh/README.md) and [iceoryx2](../bindings/iceoryx2/README.md) are separate. | Select an approved link before `open`. Do not change links behind an unresolved call. Integrity alone does not grant authority. |
| Can a replacement writer continue? | [Lockstep](../spec/NCP-2-LOCKSTEP.md) controls the shared clock. Only the application can persist the state with that clock. | A successful `take` fences older steps. A new opening or a monitor reading is not a checkpoint. Account for every intervening start, including failures. |
| Which clients contribute to a common step? | [Rounds](../spec/NCP-2-ROUNDS.md) combines a roster in fixed order. [Optional receipts](NCP-2-ROUND-RECEIPTS.md) require a trusted channel-to-member assignment. | A missing, expired or lost receipt is not proof of nonexecution. A committed batch does not prove delivery. |
| Can producers queue typed work? | [Checked calls](design/checked-calls.md) negotiate types and a lease on the owner's monotonic clock. Bound both bytes and tickets. | Cancel only unsent tickets. An owner lease bounds admission, not completion. An invalid result does not undo a known start. |
| Can independent simulations run concurrently? | [Topology](../python/examples/topology.md) joins kernel workers before dispatching worlds. Applications choose the units and combination rule. | A stalled invocation can block its wave. Set waits in the adapter. Failure stops later dispatch, not work that has started. |
| What can another program observe? | `stream` publishes numbered events. `transcript` checks an opening's recording. [Offline analysis](../benchmarks/route-evidence/README.md) checks selected evidence. | A gap may be observable only at the next event. A recorder cannot establish an unobserved effect. No reader may issue a command on that basis. |

## Verify the boundaries

The Python package requires only the standard library. Install NumPy only if you call `Array.to_numpy()`. The Rust core declares five direct dependencies. The profiles ship in the SDKs; optional use does not imply a separate distribution for each module. For example, Python imports Rounds and its receipt definitions at package initialization. It creates a receipt journal only on request. The Rust crate compiles its topology and call modules. Neither SDK needs NEST, pid-rs, a robot simulator or an optional carrier to exchange an ordinary call.

Run these commands from the repository root:

```sh
python3 -IBS scripts/check_ncp2_modules.py
python3 -OIBS scripts/check_ncp2_modules.py
PYTHONPATH=python python3 -BS python/examples/topology.py
cargo run --locked --manifest-path rust/Cargo.toml --example topology
```

The [boundary check](../scripts/check_ncp2_modules.py) inspects the Python imports in the state-machine layers and the Rust manifest and lock. It traces one ordinary Python exchange on two threads after package import. This is a regression check, not a whole-program call graph or a speed comparison. The [composition checks](../python/tests/test_composition.py) run all combinations of optional recorder and monitor, with process loss, stalls and exceptions. The [topology checks](../python/tests/test_topology.py) and [Rust tests](../rust/tests/topology.rs) cover ordered fan-in, fan-out and partial failure.

To run the real Engram service against the CREBAIN body without replacing their pinned dependencies, use the [application check](../benchmarks/application-loop/README.md). The [recorded result](../benchmarks/application-loop/RESULTS.md) covers both native NEST builds and checks the difference between a recorded reply and one the application received.

For the extra export field, the [pid-rs study](../benchmarks/route-evidence/README.md) uses a separate analysis program **after** recording. It changes neither the wire nor an SDK dependency. Its six Lean statements concern one bounded label model. They are not additional proofs of protocol implementation, simulation fidelity or physical safety.
