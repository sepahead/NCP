/-
Progress without faults. The safety theorems would also hold for an owner that executes nothing;
these lemmas show that the model executes what a correct client sends over a network that delivers
each frame once and in order. `Statements.ClosedLoopProgress` covers both endpoints through close.
-/
import NCP2.Owner
import NCP2.Dialogue

namespace NCP2

variable {H : Frame → Id} {app : App}

/-- An `open` request whose body the application accepts opens the session with the nonce of the
step's behavior. -/
theorem step_open {r : Request} {b : Behavior} {bound : Nat}
    (hprot : r.protocol = 2) (hop : r.op = .openSession) (hseq : r.seq = 0) (h_ack : r.ack = none)
    (hopen : app.opening r.body = .accept bound) :
    step H app {} r b =
      ({ session := some r.session, bound, high := 0,
         kept := some ⟨r, reply H r .ok none (.opened bound b.nonce)⟩, ended := false,
         log := [⟨r, reply H r .ok none (.opened bound b.nonce)⟩] },
       reply H r .ok none (.opened bound b.nonce)) := by
  simp [step, openStep, hprot, hop, hseq, h_ack, hopen]

/-- A call with the next sequence number and the identity of the kept response, for an operation
of the contract whose body the application finds valid and that returns a result, to an owner that
does not stop, is executed and kept. -/
theorem step_call {o : Owner} {s name v : Nat} {k : Exchange} {r : Request} {b : Behavior}
    (hs : o.session = some s) (hk : o.kept = some k) (hend : o.ended = false)
    (hstop : o.stopped = false)
    (hprot : r.protocol = 2) (hsess : r.session = s) (hseq : r.seq = o.high + 1)
    (h_ack : r.ack = some (H (.resp k.response))) (hop : r.op = .call name)
    (hknown : app.known name = true) (hvalid : b.valid = true) (hres : b.result = .result v) :
    step H app o r b =
      ({ o with high := r.seq, kept := some ⟨r, reply H r .ok none (.result v)⟩, ended := false,
                log := o.log ++ [⟨r, reply H r .ok none (.result v)⟩] },
       reply H r .ok none (.result v)) := by
  have hnlt : ¬ o.high + 1 ≤ o.high := by omega
  simp [step, checkThenAdmit, admit, answer, hs, hk, hend, hstop, hprot, hsess, hseq, h_ack, hop,
    hknown, hvalid, hres, hnlt, Ends, reply]

theorem deliver_open (s body bd : Nat) (b : Behavior) (h : app.opening body = .accept bd) :
    let t := opening body bd b
    let x := expectedExchange H s 0 none t
    deliver H app {session := s} {} t =
      some (readyClient H s x [x], readyOwner s bd x [x]) := by
  simp [deliver, opening, clientStep, step, openStep, h, reply, openBody, readyClient, readyOwner,
    expectedExchange, receipt]

theorem deliver_middle (s bd : Nat) (k : Exchange) (xs : List Exchange) {t : Turn}
    (ht : Middle app t) :
    let x := expectedExchange H s (k.request.seq + 1) (some (H (.resp k.response))) t
    deliver H app (readyClient H s k xs) (readyOwner s bd k xs) t =
      some (readyClient H s x (xs ++ [x]), readyOwner s bd x (xs ++ [x])) := by
  have hn : ¬ k.request.seq + 1 ≤ k.request.seq := by omega
  cases ht with
  | call name body value behavior known valid result =>
    simp [deliver, readyClient, readyOwner, clientStep, step, checkThenAdmit, answer, admit,
      reply, Ends, receipt, expectedExchange, hn, known, valid, result]
  | unknown name body behavior unknownOp =>
    simp [deliver, readyClient, readyOwner, clientStep, step, checkThenAdmit, answer, admit,
      reply, Ends, receipt, expectedExchange, hn, unknownOp]
  | decline name body behavior known invalid =>
    simp [deliver, readyClient, readyOwner, clientStep, step, checkThenAdmit, answer, admit,
      reply, Ends, receipt, expectedExchange, hn, known, invalid]
  | ping body behavior =>
    simp [deliver, readyClient, readyOwner, clientStep, step, checkThenAdmit, answer, admit,
      reply, Ends, receipt, expectedExchange, hn]

theorem deliver_close (s bd body : Nat) (b : Behavior) (k : Exchange) (xs : List Exchange) :
    let t := closing body b
    let x := expectedExchange H s (k.request.seq + 1) (some (H (.resp k.response))) t
    deliver H app (readyClient H s k xs) (readyOwner s bd k xs) t =
      some ({ readyClient H s x (xs ++ [x]) with ended := true },
            { readyOwner s bd x (xs ++ [x]) with ended := true }) := by
  have hn : ¬ k.request.seq + 1 ≤ k.request.seq := by omega
  simp [closing, deliver, readyClient, readyOwner, clientStep, step, checkThenAdmit, answer, admit,
    reply, Ends, receipt, expectedExchange, hn]

theorem drive_rest (s bd body : Nat) (b : Behavior) (k : Exchange) (xs : List Exchange)
    (ts : List Turn) (h : ∀ t ∈ ts, Middle app t) :
    let plan := ts ++ [closing body b]
    Completed H (drive H app (readyClient H s k xs) (readyOwner s bd k xs) plan)
      (xs ++ expected H s (k.request.seq + 1) (some (H (.resp k.response))) plan) := by
  induction ts generalizing k xs with
  | nil =>
    simp only [List.nil_append, drive, deliver_close, Option.bind_some, expected]
    refine ⟨_, _, rfl, rfl, rfl, rfl, rfl, rfl, ?_, rfl, rfl⟩
    simp [readyOwner]
  | cons t ts ih =>
    simp only [List.cons_append, drive, deliver_middle s bd k xs (h t (by simp)), Option.bind_some,
      expected]
    let x := expectedExchange H s (k.request.seq + 1) (some (H (.resp k.response))) t
    have next := ih x (xs ++ [x]) (fun a ha => h a (by simp [ha]))
    simpa [x, expectedExchange] using next

theorem honestCalls_log (H : Frame → Id) (app : App) (s : Nat) :
    ∀ (calls : List (Nat × Nat × Behavior)) (o : Owner) (seq : Nat) (p : Response) (k : Exchange),
      o.session = some s → o.kept = some k → k.response = p → o.high + 1 = seq →
      o.ended = false → o.stopped = false →
      (∀ call ∈ calls, let (name, _, behavior) := call
        app.known name = true ∧ behavior.valid = true ∧ ∃ v, behavior.result = .result v) →
      (honestCalls H app s o seq p calls).log.map (fun x => (x.request.op, x.request.body)) =
        o.log.map (fun x => (x.request.op, x.request.body)) ++
          calls.map (fun (name, body, _) => (Op.call name, body))
  | [], _, _, _, _, _, _, _, _, _, _, _ => by simp [honestCalls]
  | (name, body, b) :: rest, o, seq, p, k, hs, hk, hp, hh, hend, hstop, hcalls => by
    obtain ⟨hknown, hvalid, v, hres⟩ := hcalls (name, body, b) (by simp)
    subst hp
    let r : Request := ⟨2, s, seq, .call name, some (H (.resp k.response)), body⟩
    let x : Exchange := ⟨r, reply H r .ok none (.result v)⟩
    have hstep := step_call (H := H) (app := app) (r := r) (b := b)
      hs hk hend hstop rfl rfl hh.symm rfl rfl hknown hvalid hres
    have ih := honestCalls_log H app s rest
      { o with high := seq, kept := some x, ended := false, log := o.log ++ [x] }
      (seq + 1) x.response x hs rfl rfl rfl rfl hstop (fun c hc => hcalls c (by simp [hc]))
    dsimp only [x, r] at hstep ih
    simp only [honestCalls, hstep]
    rw [ih]
    simp

end NCP2
