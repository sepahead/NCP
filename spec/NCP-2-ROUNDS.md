# NCP 2 profile: rounds

Status: a profile of NCP 2.0, release candidate, revision 3 of 17 November 2026. Section 9 lists the changes of each revision. The profile is provisional: section 7 names the design work that remains before a consumer depends on it.
This document is normative. The key words MUST, MUST NOT, SHOULD, SHOULD NOT, and MAY are to be interpreted as described in RFC 2119 and RFC 8174 when, and only when, they appear in all capitals.
This text clarifies revision 3 for [NCP 2 specification](NCP-2.md) revision 8 and changes nothing in it. Python provides `ncp.Rounds`, `ncp.RoundRecord` and `ncp.rounds.report`. Rust provides `ncp::Rounds`, `ncp::RoundRecord` and `ncp::rounds::report`.

## 1. Purpose

One owner, such as a simulated world, serves many agents, each in its own session (specification, section 16).
In each round, every agent sends one request. The owner applies the requests of a round together, in a fixed order, and tells every agent which requests the round applied.
For the same accepted requests, a deterministic application gets the same input order regardless of arrival order.
An agent that receives an `ok` response can check which requests the round applied, including its own.

## 2. Terms

| Term | Meaning |
| --- | --- |
| Member | A name of 1 to 128 characters from a list that the owner fixes when it starts. The order of the list is the member order. |
| Round | A step of the owner. Rounds are numbered 1, 2, 3, and so on. |
| Round operation | The operation of the contract that the owner serves in rounds. |
| Deadline | A duration that the owner fixes when it starts. |
| History identity | 32 lowercase hexadecimal characters that the owner draws from at least 128 bits of a cryptographically secure random generator when it starts. |

## 3. Feature

1. A client asks for the profile with the feature `ncp.rounds` and the parameters `{"rev": [3]}` in its `open` request: the revisions of this profile that it speaks (specification, section 17, rule 1). An owner reads only the member `rev` of these parameters. An owner of this revision enables the feature only if `rev` is an array that has the integer 3.
2. An owner that serves the profile enables the feature with the parameters `{"rev": 3, "closed": K, "history": H}`: the last round that closed when the owner answered, and its history identity. Accepting an `open` changes no state of the profile (specification, rule 7.1.8).
3. A client MUST NOT send a request of the round operation in a session whose `open` response does not enable the feature with `rev` 3 and these members.

## 4. Requests

1. The body of a request of the round operation MUST be an object with the member `ncp.round`: an object with exactly the members `agent`, a string, and `round`, the number of a round: an integer from 1. The other members of the body belong to the application.
2. A client sends round K + 1 only after the response to its request for round K, as the specification requires for any two requests of a session.

## 5. Owner rules

All sessions for one world share one coordinator and one monotonic clock for deadlines.
The coordinator keeps the last closed round (0 at the start), each excluded member and its missed round, and each current binding.
A binding names a particular opening, not just the session identifier.
The core checks the operation and its request schema before the checks below. A schema mismatch gives `body_invalid` without a profile reason.

1. The owner declines a request of the round operation (specification, section 7.3, rule 12) for the first of these checks that holds, with its code, its reason, and its facts in the member `ncp.rounds`:

   | Check | Code | `ncp.reason` | `ncp.rounds` |
   | --- | --- | --- | --- |
   | 1. The session did not enable the feature (rule 3.3). | `body_invalid` | `ncp.rounds.feature` | none |
   | 2. The body has no `ncp.round` member as rule 4.1 defines it. | `body_invalid` | none | none |
   | 3. `agent` is not a member. | `body_invalid` | `ncp.rounds.member` | none |
   | 4. An earlier round K failed (rule 8). | `conflict` | `ncp.rounds.stopped` | `{"failed": K}` |
   | 5. The session is bound to another member. | `conflict` | `ncp.rounds.bound` | none |
   | 6. The member is excluded: it missed round K. | `conflict` | `ncp.rounds.excluded` | `{"missed": K}` |
   | 7. The member is bound to another session. | `conflict` | `ncp.rounds.bound` | none |
   | 8. `round` is not the number of the last closed round K plus 1. | `conflict` | `ncp.rounds.round` | `{"next": K + 1}` |
   | 9. The member already has a request in the open round. | `conflict` | `ncp.rounds.duplicate` | none |

   A declined request never executes, and the session goes on. The body of the response SHOULD say which check held, in its member `detail`. A client acts on the code, the reason, and the facts, not on `detail` (specification, rule 7.6.8).
2. After these checks the application can decline a body that it cannot consume with `body_invalid` (specification, rule 7.3.12). This happens before binding or reserving a place. Otherwise the owner accepts the request: it binds the member to the opening, if not already bound, and adds the request to the round. A round opens when the owner accepts its first request.
3. A round closes when it has a request from every member not excluded or when the deadline is reached, whichever comes first. At or after the deadline the owner accepts no new request for that round. The owner MUST NOT close a round for application between accepting a request and adding it. If the owner cannot finish adding a request, rule 8 applies.
4. When round K closes, every member that is not excluded and has no request in round K is excluded from every later round.
5. The owner then applies the requests of round K once, in member order. Each input includes its own body and the contents of its arrays (specification, section 5). Attachment indices are local to that request. The owner responds to each request with `ok`, subject to rules 6 and 8. The body is the application's result for that member, an object with the additional member `ncp.round_record`:

   | Member | Value |
   | --- | --- |
   | `round` | K. |
   | `agents` | The names of the members whose requests round K applied, in member order. |
   | `requests` | An array (specification, section 5) of dtype `u8` and shape `[n, 32]`, where n is the length of `agents`. Row i is the identity of the request of `agents[i]`, as 32 bytes. |
   | `missing` | The names of the members that rule 4 excluded when round K closed, in member order. |

6. Every `ok` response of round K carries the same record. If a member's encoded response exceeds its negotiated session bound, the core exchange answers that member with `ended` and `result_too_large` (`executed` = yes) while round K still applied its request; the other members whose responses fit receive `ok` with the record.
7. When the session ends, the owner releases its binding before sending a terminal response, including an `ok` response to `close`. The exchange retains the response as required by specification rule 7.3.13. Another opening can bind the member unless it is excluded. Neither a repeated response nor later transport cleanup releases a replacement binding.
8. If the application fails to apply round K or cannot finish adding an accepted request, the owner stops at K. It reports K as the last closed round and responds `ended` with `owner_failure` to each accepted request of K. The owner never applies a partial batch to work around an interrupted reservation. It admits no member to round K + 1 before it knows whether K succeeded. After failure, rule 1 declines later requests.
9. **Restart.** The owner keeps the state of these rules across sessions, in memory. An owner that restarts starts again: round 0 is the last closed round, no member is excluded or bound, and the history identity is new. A client that sees another history identity in a report knows that the rounds started again.

The owner MUST be able to accept requests of other sessions while requests of the open round wait for it to close. Serve each session in its own thread or task, as the Unix domain socket, TCP, and Zenoh servers of the reference SDKs do.

## 6. Client rules

1. After an `ok` response to a request of the round operation, a client MUST check that `agents` in `ncp.round_record` lists its member, and that the same row of `requests` holds the identity of its request. If not, the client MUST treat the response as a protocol error.
2. A client whose request was declined with the reason `ncp.rounds.excluded` can expect no later round to apply a request of that member while the history identity stays the same.
3. After the reason `ncp.rounds.round`, the client MAY send the request again for the round of the facts, `next`.

## 7. Properties and limits

- **Order.** The inputs of round K are its requests in member order. If the application applies them deterministically, the result of round K does not depend on the order in which the requests arrived.
- **Agreement.** Compare the records in `ok` responses from one history and round. Compare the names and identity bytes, not the attachment indices, which can differ by response. The identities are digest fields of complete requests, including their attachments. A verifier with the request frames can check each row. Authenticated frames require the key (specification, section 13.2). A missing response is not evidence that the member was absent.
- **Liveness.** A missing member delays the admission decision only until the first deadline it misses. It delays no later round. The deadline is not a response time guarantee. An accepted request still has to finish entering the round, the application must return and the server threads must make progress.
- **Timing.** Different arrival times can change the set of requests. A record identifies the inputs but does not contain their bodies or array bytes. Replay also needs those frames and a suitable application state.
- **New sessions, no rejoining.** A member whose session ends can continue in a new session, if it sends its next request before the round closes without it. An excluded member cannot take part again while the owner runs.
- **Size.** The record grows linearly per response with the number of members (32 bytes plus the member name per applied request), giving quadratic total identity bandwidth (`32 * n^2` bytes per round across `n` members). Every member's negotiated session bound (specification, section 7.1) must hold both its application result and the round record.
- **No recovery yet.** A new opening reports the last closed round, not whether a lost request ran or what it returned. A round can close before application finishes. A failed round stops this history. The first valid claim binds a member; a shared key does not identify individual agents. Applications that need recovery or separate authority for each member need additional mechanisms before depending on this profile.
- **Time limits.** A request waits in the owner until its round closes. A client's time limit for a request of the round operation MUST exceed the deadline and the time of a step; otherwise it ends a session whose request is still in the round.
- **Evidence.** The [bounded search](../model/README.md) checks selected two- and three-member schedules. The [Lean model](../formal/README.md) checks the reservation barrier, ordering, record agreement, exclusion and failure in its transition system. These claims do not verify callback payloads, thread scheduling, socket cleanup or application effects.

### 7.1 Implementation and conformance checks (informative)

In Python the callback receives `(member, body)` pairs with `ncp.Array` values. Use `ncp.rounds.RequestStep(callback)` for `(member, request)` pairs, including the identity.
In Rust use `ncp::rounds::with_frames(callback)` with `Rounds::new` or `Rounds::with_clock`. Each `(member, frame)` contains that request's identity, message and array bytes.
The JSON-only Rust callback declines attached commands before reserving a place. It cannot apply a descriptor in place of the command.
The [typed example](../rust/examples/rounds_frames.rs) and [cross-language check](../python/tests/test_profile_safety.py) use two different `u32[1]` inputs with the same descriptor.

For a concurrent check, use two members with the same attachment index but different values. Compare both callback inputs and their request identities in member order.
Give only one member a bound too small for its result. The other member's record still includes both requests.
Replace the ended opening before closing its socket. Repeat the old request and close that socket. The replacement keeps the binding.
Check the same cuts after an application failure. In that case, every participant has an uncertain outcome and the coordinator stops instead of accepting a replacement round.
See the [Python tests](../python/tests/test_profile_safety.py) and [Rust tests](../rust/tests/profile_safety.rs).

## 8. Example

A request of round 7 and the response to it, with three members, one of which sent nothing in time:

```text
open features: {"ncp.rounds": {"rev": [3]}}   reported: {"ncp.rounds": {"rev": 3, "closed": 6, "history": "8c1d…"}}
request body:  {"ncp.round": {"agent": "drone-2", "round": 7}, "thrust": [0.1, 0.0, 9.8]}
response body: {"position": [1.0, 2.0, 3.5],
                "ncp.round_record": {"round": 7, "agents": ["drone-1", "drone-2"],
                                     "requests": {"ncp.array": {"dtype": "u8", "shape": [2, 32], "att": 0}},
                                     "missing": ["drone-3"]}}
```

A request for round 9 while round 7 is open gets `declined` with `conflict` and the body `{"detail": "round: round 9 is not open; the next round is 7", "ncp.reason": "ncp.rounds.round", "ncp.rounds": {"next": 7}}`.

## 9. Changes

### 9.1 Revision 3 (17 November 2026)

An advisory design review found that the profile had no feature, no revision on the wire, no reasons that a program can read, and no rule for a restart. It also outlined a redesign, which it called revision 3: a join that gives a member the verdict on a lost request, a chained round identity, and a miss rule. This revision makes only the first changes; that redesign becomes revision 4, after a model check.

- Section 3: the feature `ncp.rounds`, its revision, and a report of the last closed round and the history identity.
- Rule 5.1: the order of the checks, the code `conflict` for a state that does not permit the request, the reasons `ncp.rounds.*`, and their facts, from revision 7 of the specification. The review's table gave `conflict` and one reason, `ncp.rounds.member`, to an unknown member and to a member or session bound to another. An unknown member is never accepted while the owner runs, so it gets `body_invalid` with `ncp.rounds.member`; a binding can end, so it gets `conflict` with `ncp.rounds.bound`.
- Rule 5.9: what a restart does.
- Section 7: the limits that remain, and the client's time limit.

### 9.2 Revision 2 (13 November 2026)

Revision 2 follows revision 3 of the specification: a request that breaks a rule of this profile is declined, not rejected, and a member whose session ends can take a new session.
