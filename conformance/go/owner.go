package witness

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"strings"
	"unicode/utf8"
)

// Exact application document from vectors.json, not a reserialization.
const Contract = `{"ncp_contract":1,"application":"conformance","version":"2","operations":{"step":{},"fail":{},"big":{},"flaky":{},"typed":{"ncp.schema":{"request":{"type":"object","required":["n"],"properties":{"n":{"type":"integer","minimum":0,"maximum":9},"v":{"ncp.array":{"dtype":"f64","shape":[null]}}},"additionalProperties":false}}}},"streams":{"sensor":{}}}`
const application = "conformance"

var contractID = fmt.Sprintf("%x", sha256.Sum256([]byte(Contract)))

// Owner handles one session sequentially. The zero value is ready to use.
type Owner struct {
	kept                   *Frame
	high                   int
	ended, stopping, flaky bool
}

// Stop models section 9.2.9 for in-memory scenarios. A pipe stops between
// frames by writing Notice("shutdown") instead and returning immediately.
func (o *Owner) Stop() { o.stopping = true }
func (o *Owner) Notice(code string) *Frame {
	body := Object{}
	if o.kept != nil {
		body = Object{"session": o.kept.Message["session"], "kept": o.kept.ID}
	}
	return small(nil, "ended", code, body)
}

func reply(q *Frame, outcome string, code, body any, arrays [][]byte) (*Frame, error) {
	m := Object{"ncp": 2, "session": nil, "seq": nil, "request": nil, "outcome": outcome, "code": code, "body": body}
	if q != nil {
		m["session"] = q.Message["session"]
		m["seq"] = q.Message["seq"]
		m["request"] = q.ID
	}
	return Encode(m, arrays, Handshake)
}
func small(q *Frame, outcome string, code, body any) *Frame {
	f, err := reply(q, outcome, code, body, nil)
	if err != nil {
		panic(err)
	} // bounded, locally generated protocol fields
	return f
}
func reject(q *Frame, code string) *Frame { return small(q, "rejected", code, Object{}) }
func end(q *Frame, code string) *Frame    { return small(q, "ended", code, Object{}) }

func validOffer(b Object) bool {
	_, integer := b["bound"].(int)
	app := str(b["application"])
	if !integer || app == "" || utf8.RuneCountInString(app) > 128 || !identity.MatchString(str(b["contract"])) {
		return false
	}
	for k, v := range b {
		switch k {
		case "bound", "application", "contract":
		case "run":
			s, ok := v.(string)
			if !ok || utf8.RuneCountInString(s) > 256 {
				return false
			}
		case "features":
			f := obj(v)
			if f == nil || len(f) > 32 {
				return false
			}
			for key, p := range f {
				if !name.MatchString(key) || obj(p) == nil || has(obj(p), "ncp.array") {
					return false
				}
			}
		default:
			return false
		}
	}
	return true
}
func (o *Owner) open(q *Frame) *Frame {
	b := obj(q.Message["body"])
	if q.Message["ack"] != nil || !validOffer(b) {
		return reject(q, "body_invalid")
	}
	if b["application"] != application || b["contract"] != contractID {
		return reject(q, "contract_mismatch")
	}
	if n := natural(b["bound"]); n < Handshake || n > MaxBound {
		return reject(q, "bound_unacceptable")
	}
	if o.stopping {
		return reject(q, "refused")
	}
	var salt [16]byte
	rand.Read(salt[:])
	o.kept = small(q, "ok", nil, Object{"bound": Handshake, "application": application, "contract": contractID, "implementation": "go-witness/2", "nonce": hex.EncodeToString(salt[:]), "features": Object{}})
	return o.kept
}

// Handle only accepts frames decoded under the owner's bound. It returns
// ErrFrame for a binding error; a protocol rejection is a normal reply.
func (o *Owner) Handle(q *Frame) (*Frame, error) {
	m := q.Message
	if len(q.Raw) > Handshake {
		return nil, ErrFrame
	}
	if Foreign(m) {
		return reject(q, "wrong_protocol"), nil
	}
	if !Request(m) {
		return nil, ErrFrame
	}
	seq, op := natural(m["seq"]), str(m["op"])
	if o.kept == nil {
		if seq != 0 {
			return end(q, "session_expired"), nil
		}
		if op != "open" {
			return reject(q, "not_open"), nil
		}
		return o.open(q), nil
	}
	last := o.kept.Message
	high := o.high
	switch {
	case m["session"] != last["session"]:
		return reject(q, "wrong_session"), nil
	case seq == high && q.ID == last["request"]:
		return o.kept, nil
	case seq == high:
		return reject(q, "seq_conflict"), nil
	case seq < high:
		return reject(q, "seq_stale"), nil
	case seq > high+1:
		return reject(q, "seq_gap"), nil
	case o.ended:
		return reject(q, "session_ended"), nil
	case m["ack"] == nil:
		return reject(q, "ack_missing"), nil
	case m["ack"] != o.kept.ID:
		return reject(q, "ack_mismatch"), nil
	case op == "open":
		return reject(q, "already_open"), nil
	case o.stopping:
		return end(q, "shutdown"), nil
	}
	// Reserve the sequence before invoking the fixed handler. Like the rest
	// of Handle this transition is sequential, with no external callbacks.
	o.kept, o.high = nil, seq
	o.kept = o.execute(q, op)
	o.ended = op == "close" || o.kept.Message["outcome"] == "ended"
	return o.kept, nil
}

// This is just the supplied typed operation's request schema.
func typed(b Object) bool {
	if n := natural(b["n"]); n < 0 || n > 9 {
		return false
	}
	for k, v := range b {
		switch k {
		case "n":
		case "v":
			desc := obj(obj(v)["ncp.array"])
			shape, _ := desc["shape"].([]any)
			if desc["dtype"] != "f64" || len(shape) != 1 {
				return false
			}
		default:
			if !strings.HasPrefix(k, "ncp.") {
				return false
			}
		}
	}
	return true
}

func (o *Owner) execute(q *Frame, op string) *Frame {
	body := q.Message["body"]
	b := obj(body)
	invalid := func() *Frame { return small(q, "declined", "body_invalid", Object{"detail": "invalid"}) }
	result, arrays := Object{"echo": body}, q.Arrays
	switch op {
	case "ncp.ping", "close":
		return small(q, "ok", nil, Object{})
	case "typed":
		if !typed(b) {
			return invalid()
		}
	case "step":
		if len(b) == 1 && b["invalid"] == true {
			return invalid()
		}
		if len(b) == 1 && b["conflict"] == true {
			return small(q, "declined", "conflict", Object{"detail": "busy", "ncp.reason": "conformance.busy"})
		}
	case "flaky":
		if !o.flaky {
			o.flaky = true
			return invalid()
		}
	case "fail":
		return end(q, "owner_failure")
	case "big":
		n := natural(b["size"])
		if n < 0 {
			return invalid()
		}
		if n > maxJSON {
			// Account for the exact JSON region without constructing a huge string.
			empty := small(q, "ok", nil, Object{"blob": ""})
			j, _, _ := lengths(empty.Raw, Handshake)
			size := align(12+len(strings.TrimRight(string(empty.Raw[12:12+j]), " "))+n) - 12
			if size > maxInt {
				return end(q, "owner_failure")
			}
			return small(q, "ended", "result_too_large", Object{"json": size, "limit": maxJSON})
		}
		result, arrays = Object{"blob": strings.Repeat("z", n)}, nil
	default:
		return small(q, "declined", "unknown_op", Object{})
	}
	f, err := reply(q, "ok", nil, result, arrays)
	if limit, ok := err.(*tooLarge); ok {
		detail := Object{"size": limit.size, "bound": Handshake}
		if limit.json > maxJSON {
			detail = Object{"json": limit.json, "limit": maxJSON}
		}
		return small(q, "ended", "result_too_large", detail)
	}
	if err != nil {
		return end(q, "owner_failure")
	}
	return f
}

func writeFrame(w io.Writer, f *Frame) error {
	n, err := w.Write(f.Raw)
	if err == nil && n != len(f.Raw) {
		return io.ErrShortWrite
	}
	return err
}

// Serve reads one connection until EOF, bad frame, or a local stop between
// replies. The caller owns the pipes and must close them on return.
func Serve(r io.Reader, w io.Writer, stop func() bool) error {
	var owner Owner
	for {
		if stop != nil && stop() {
			return writeFrame(w, owner.Notice("shutdown"))
		}
		q, err := Read(r, Handshake)
		if err == io.EOF {
			return nil
		}
		var f *Frame
		if err == nil {
			f, err = owner.Handle(q)
		}
		if errors.Is(err, ErrFrame) {
			return writeFrame(w, owner.Notice("bad_frame"))
		}
		if err != nil {
			return err
		}
		if err = writeFrame(w, f); err != nil {
			return err
		}
	}
}
