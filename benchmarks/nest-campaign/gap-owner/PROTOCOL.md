# G1: Does the observer see the same electrical coupling?

Plan dated 28 December 2026, before any pilot. This study is about simulator output, not the behavior of a physical system. It is separate from the spike-time and routing studies.

## Question

Can the [two NCP owners](../rust-owner/README.md) return all available spikes and voltage samples from a NEST kernel with a gap junction? Does each reply contain the same events as the corresponding direct read? Does the second cell respond to the coupling? Keep both cells in the same NEST kernel. Do not connect an electrical edge across NCP sessions.

## Fixed settings

Use NCP `52716db0f7448b1caf7ddc1bb9ddd788d34f69a0`, Python 3.11.15 with NumPy 1.26.4 and NEST 3.10.0, then Python 3.11.13 with NumPy 2.4.6 and NEST 3.11.0. Use the matching Rust/PyO3 owner from the paired checks. Retain a hash for the extension and every relevant source file. Use one local process per simulation. Only its main thread calls NEST. Require OpenMP, one virtual process per requested thread and the correct placement of both cells.

Use two `hh_psc_alpha_gap` cells. Cell 1 receives a constant current. Cell 2 receives no external current. Connect the cells in both directions with `gap_junction` weight 0.5. Use `make_symmetric` on one pair. Do not set a synaptic delay on this edge. Verify the source, target and weight of both directions. Use NEST waveform relaxation with a 1 ms communication interval, interpolation order 3, tolerance 0.0001 and at most 30 iterations. The integration step is 0.1 ms. Reject a reported failure to converge. Record both cells with a spike recorder and a multimeter at 0.1 ms. Use integer grid steps. Do not silently fill the last millisecond of voltage data.

## Schedule

1. First run a separate pilot with 205 pA, seed 101 and two threads on each build. Require the direct and both owner routes to work. Retain failed setups. Fix setup errors in a new attempt with an explicit amendment, never by replacing the original trial.
2. For the measured blocks, use 170, 185, 200, 215 and 230 pA, in order. Assign seeds 20261291 through 20261295, respectively. For each input run one, then two threads. Reserve the last two inputs as holdouts. Do not tune on the input set.
3. In each condition first run the direct, stepped simulation **without the electrical connection**. Next run the connected network directly in one 100 ms call, then directly in 100 calls of 1 ms each. Clear the devices after each read. Finally run the NCP Python and Rust owners separately for the same 100 steps. Use a new interpreter for each arm and no retries. The deadline for each child is 120 seconds. Retain failed outputs. Stop a build after a failure. Do not draw a substitute input.
4. Test the owner with a premature step, a prepare with a different thread count, a duplicate prepare, skipped and stale ticks, and a premature finish. Expect no simulated advance on any decline. Join both the entry and return log for every accepted step to its request, opening, session and the same process and thread. Check the final clock and a clean exit.

## Endpoints

Use the direct connected stepped run as the primary reference. Compare spike and voltage records separately. Match the exact multiset of cell, grid step and binary64 offset or voltage in **each** reply. Preserve multiplicity, signed zero and quiet replies. Compare the whole and stepped runs again without reply numbers. Compare each thread count to its own reference. Do not pool NEST versions.

Require nonempty spike data, at least one quiet spike read and finite observations. Require one voltage per cell at steps 1 through 990 inclusive. Verify all transcripts and all six array types. Require cell 2's voltage trace to differ from the disconnected trace. Report the maximum absolute voltage difference for cell 2. This is a sensitivity control, not a target amount of synchronization. Validate the reader with changed cells, voltage bits, reply positions, an absent direction and a changed thread count. Reject incomplete, contradictory or extra evidence.

The unit is a matched five-arm condition. The five currents are chosen inputs, not five stochastic replications. Report the count of exact matches and the range over inputs. A match does not prove numerical accuracy of the NEST solver, convergence for another network, compatibility of a distributed gap junction or a speed advantage.
