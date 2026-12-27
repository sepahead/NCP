package witness

import (
	"bytes"
	"fmt"
)

// One recorder role per session ID; each acceptance of open can have its own
// independent high-water mark. Only the selected opening applies to a client.
type history struct {
	*Summary
	log       *audit
	attempts  map[string]*attempt
	chains    []*opening
	byReply   map[string]*opening // includes old tips for stale/duplicate checks
	waiting   *attempt            // client only
	terminal  bool
	firstOpen string // includes a late successful reply, even if never selected
	preNonce  bool
}

type opening struct {
	high          int
	tip           string
	ended, closed bool
}

type attempt struct {
	seq                int
	op, ack            string
	foreign, shutdown  bool
	arrivals, eligible int    // owner only
	reply              []byte // first admitted positive-sequence response
}

func (h *history) violation(msg string) { h.Problems = true; h.log.problem(msg) }
func (h *history) client() bool         { return h.Role == "client" }
func (h *history) selected() *opening {
	if len(h.chains) == 0 {
		return nil
	}
	return h.chains[0]
}
func (o *opening) next(q *attempt) bool {
	if q.seq == 0 {
		return o == nil && q.op == "open" && q.ack == ""
	}
	return o != nil && !o.ended && q.seq == o.high+1 && q.ack == o.tip && q.op != "open"
}

func (a *audit) observe(raw []byte, sent bool) {
	f, err := Decode(raw, MaxBound)
	if err != nil {
		a.problem("bad frame")
		return
	}
	m := f.Message
	sid := str(m["session"])
	h := a.sessions[sid]
	if m["session"] == nil && has(m, "outcome") {
		h = a.sessions[str(obj(m["body"])["session"])]
		if !Response(m) {
			if h != nil {
				h.violation("bad notice or wrong version")
			} else {
				a.problem("bad notice")
			}
			return
		}
		a.notice(h, m, sent)
		return
	}
	// Foreign requests can have arbitrary members, even all the fields of a
	// response. Once the role is known, a client must still check reply versions.
	foreign := Foreign(m)
	req := foreign || Request(m)
	if foreign && h != nil && h.client() && !sent {
		h.violation("foreign response version")
		return
	}
	if !req && !Response(m) {
		a.problem("not an exchange message")
		return
	}
	if h == nil {
		role := "owner"
		if req == sent {
			role = "client"
		}
		h = &history{Summary: &Summary{Role: role}, log: a, attempts: map[string]*attempt{}, byReply: map[string]*opening{}}
		a.sessions[sid] = h
		a.Sessions = append(a.Sessions, h.Summary)
	}
	if (req == sent) != h.client() {
		h.violation("direction")
	}
	if req {
		h.arrive(f, foreign)
	} else {
		h.answer(f)
	}
}

func (a *audit) notice(h *history, m Object, sent bool) {
	if m["code"] != "shutdown" && m["code"] != "bad_frame" {
		a.problem("unexpected nameless code")
		return
	}
	b := obj(m["body"])
	if h == nil {
		if len(b) != 0 {
			a.problem("notice names unknown session")
			return
		}
		for _, s := range a.sessions {
			for _, o := range s.chains {
				if !o.ended {
					a.problem("unresolved notice")
					return
				}
			}
		}
		return
	}
	id := str(b["kept"])
	o := h.byReply[id]
	if o == nil || o.tip != id {
		h.violation("notice names wrong response")
		return
	}
	if sent == h.client() {
		h.violation("notice direction")
		return
	}
	o.ended = true
	if h.client() {
		h.terminal = true
		if q := h.waiting; q != nil && q.ack == id {
			h.waiting = nil
		}
	}
}

func (h *history) arrive(f *Frame, foreign bool) {
	q := h.attempts[f.ID]
	if q == nil {
		m := f.Message
		q = &attempt{seq: natural(m["seq"]), op: str(m["op"]), ack: str(m["ack"]), foreign: foreign}
		h.attempts[f.ID] = q
	}
	if h.client() {
		if h.terminal || !h.selected().next(q) {
			h.violation("client order")
		}
		if h.waiting != nil && h.waiting != q {
			h.violation("concurrent requests")
			return
		}
		h.waiting = q
		return
	}
	q.arrivals++
	if q.seq == 0 || h.byReply[q.ack] != nil {
		q.eligible++
	}
}

// For identical arrivals, admissions and repeats need a copy recorded after
// the predecessor. Other answers can take either class, so spend early copies
// first. This leaves a matching assignment whenever one exists, without
// imposing FIFO across connections. Current-tip checks are separate.
func (h *history) consume(q *attempt, needsPredecessor bool) bool {
	if q.arrivals == 0 {
		h.violation("extra response")
		return false
	}
	if needsPredecessor && q.eligible == 0 {
		h.violation("request predates predecessor")
	}
	if q.eligible > 0 && (needsPredecessor || q.eligible == q.arrivals) {
		q.eligible--
	}
	q.arrivals--
	return true
}

// Historical v1 may omit (not null out) the nonce, but then there must
// be exactly one distinct successful open response for this session ID.
func (h *history) checkOpening(f *Frame) bool {
	body := obj(f.Message["body"])
	if body == nil || has(body, "ncp.array") {
		h.violation("opening body is not an object")
		return false
	}
	missing := !has(body, "nonce")
	if missing && h.log.Version == 1 {
		if h.firstOpen != f.ID {
			h.log.Warnings = append(h.log.Warnings, fmt.Sprintf("record %d: v1 session %s lacks a nonce; distinct openings across restarts cannot be established", h.log.record, f.Message["session"]))
		}
	} else {
		salt := str(body["nonce"])
		previous := h.log.nonces[salt]
		if !nonce.MatchString(salt) || previous != "" && previous != f.ID {
			h.violation("missing, invalid or reused nonce")
			return false
		}
		h.log.nonces[salt] = f.ID
	}
	if h.firstOpen == "" {
		h.firstOpen, h.preNonce = f.ID, missing
	} else if h.firstOpen != f.ID && (h.preNonce || missing) {
		h.violation("distinct opening alongside a pre-nonce response")
		return false
	}
	return true
}

func (h *history) answer(f *Frame) {
	m := f.Message
	q := h.attempts[str(m["request"])]
	if q == nil || q.seq != natural(m["seq"]) {
		h.violation("unmatched response")
		return
	}
	outcome, code := str(m["outcome"]), str(m["code"])
	rejected := outcome == "rejected"
	expired := outcome == "ended" && code == "session_expired"
	shutdown := outcome == "ended" && code == "shutdown"
	if !h.client() && !h.consume(q, !rejected && !expired) {
		return
	}
	if q.foreign && (!rejected || code != "wrong_protocol") {
		h.violation("foreign request not rejected correctly")
		return
	}
	// Validate late openings too, before deciding whether the client accepts one.
	if q.seq == 0 && q.op == "open" && outcome == "ok" && !h.checkOpening(f) {
		return
	}
	if h.client() {
		if h.waiting != q {
			if !rejected && !expired && !shutdown && q.reply != nil && !bytes.Equal(q.reply, f.Raw) {
				h.violation("changed late response")
			}
			return
		}
		h.waiting = nil
		if outcome == "ended" || rejected && q.seq > 0 {
			h.terminal = true
		}
	}
	if rejected || expired {
		return
	}
	if shutdown {
		o := h.byReply[q.ack]
		if q.reply != nil || (!q.shutdown && !o.next(q)) || o == nil {
			h.violation("shutdown on wrong chain")
			return
		}
		o.ended = true
		q.shutdown = true
		return
	}
	if q.shutdown {
		h.violation("admission after shutdown")
		return
	}
	if q.reply != nil && !bytes.Equal(q.reply, f.Raw) {
		h.violation("changed response")
		return
	}
	if o := h.byReply[f.ID]; o != nil {
		if o.tip != f.ID {
			h.violation("no longer retained")
		}
		return
	}
	// Count the observed admission even when its order is invalid; mark the
	// problem without letting an invalid branch advance a different chain.
	h.Requests++
	if outcome == "declined" {
		h.Declined++
	}
	o := h.byReply[q.ack]
	if !o.next(q) || q.seq == 0 && outcome != "ok" {
		h.violation("admission order")
		return
	}
	if q.seq == 0 {
		o = &opening{}
		h.chains = append(h.chains, o)
	} else {
		q.reply = f.Raw
	}
	o.tip = f.ID
	o.high = q.seq
	o.closed = q.op == "close" && outcome == "ok"
	o.ended = o.closed || outcome == "ended"
	h.byReply[f.ID] = o
}

func (h *history) finish() {
	if h.waiting != nil {
		h.violation("unanswered client request")
	}
	for id, q := range h.attempts {
		if q.arrivals != 0 {
			h.violation(fmt.Sprintf("%d unanswered arrivals for %s", q.arrivals, id))
		}
	}
	h.Complete = len(h.chains) > 0 && !h.Problems
	for _, o := range h.chains {
		if !o.closed {
			h.Complete = false
		}
	}
}
