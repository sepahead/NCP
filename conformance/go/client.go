package witness

import (
	"crypto/rand"
	"errors"
	"fmt"
	"io"
	"time"
)

// Client is a sequential state machine for the corpus contract. Lossy and
// Retries exercise delivery events in memory only; Exchange uses pipes.
type Client struct {
	Seq                    int
	Opened, Ended          bool
	Lossy                  bool
	Retries                int
	bound, requested, left int
	session                string
	ack                    any
	pending                *Frame
}

func NewClient(bound int) *Client {
	var b [16]byte
	rand.Read(b[:])
	b[6] = b[6]&15 | 0x40
	b[8] = b[8]&63 | 0x80
	return &Client{session: fmt.Sprintf("%x-%x-%x-%x-%x", b[:4], b[4:6], b[6:8], b[8:10], b[10:]), bound: Handshake, requested: bound}
}

type Verdict struct {
	Kind, Code, Executed, Reason string
	Reply                        *Frame
}

var ErrUsage = errors.New("invalid call or client state")

func (c *Client) Begin(op string, body any, arrays [][]byte) (*Frame, error) {
	if c.Ended || c.pending != nil || !name.MatchString(op) || (op == "open") == c.Opened {
		return nil, ErrUsage
	}
	seq := c.Seq + 1
	if op == "open" {
		if c.requested < Handshake || c.requested > MaxBound || body != nil || len(arrays) != 0 {
			return nil, ErrUsage
		}
		seq = 0
		body = Object{"application": application, "contract": contractID, "bound": c.requested}
	}
	q, err := Encode(Object{"ncp": 2, "session": c.session, "seq": seq, "op": op, "ack": c.ack, "body": body}, arrays, c.bound)
	if err == nil {
		c.pending = q
		c.left = c.Retries
	}
	return q, err
}
func (c *Client) finish(code, executed string) Verdict {
	c.Ended = true
	c.pending = nil
	return Verdict{Kind: "ended", Code: code, Executed: executed}
}
func (c *Client) Timeout() Verdict {
	if c.Lossy && c.pending != nil && c.left > 0 {
		c.left--
		return Verdict{Kind: "resend"}
	}
	return c.finish("local.timeout", "unknown")
}
func (c *Client) Closed() Verdict { return c.finish("local.closed", "unknown") }
func (c *Client) unrelated(code string) Verdict {
	if c.Lossy {
		return Verdict{Kind: "ignored"}
	}
	return c.finish(code, "unknown")
}

func (c *Client) opened(b Object) bool {
	n := natural(b["bound"])
	if n < Handshake || n > c.requested || b["application"] != application || b["contract"] != contractID || str(b["implementation"]) == "" || !nonce.MatchString(str(b["nonce"])) {
		return false
	}
	// This client requests no features, hence accepts no feature keys.
	if f := obj(b["features"]); has(b, "features") && (f == nil || len(f) > 0) {
		return false
	}
	c.bound = n
	c.Opened = true
	return true
}

// Receive handles one event while a request is pending. nil means bad frame.
func (c *Client) Receive(f *Frame) Verdict {
	q := c.pending
	if q == nil {
		return c.unrelated("local.protocol")
	}
	if f == nil || len(f.Raw) > c.bound {
		return c.unrelated("local.bad_frame")
	}
	m := f.Message
	// A foreign version cannot certify nonexecution, even with our ack.
	if version := natural(m["ncp"]); version >= 0 && version != 2 {
		return c.unrelated("local.protocol")
	}
	if !Response(m) {
		return c.unrelated("local.bad_frame")
	}
	b := obj(m["body"])
	k, why := str(m["outcome"]), str(m["code"])
	if m["session"] == nil && !c.Lossy {
		executed := "unknown"
		if (why == "bad_frame" || why == "shutdown") && c.ack != nil && b["session"] == c.session && b["kept"] == c.ack {
			executed = "no"
		}
		return c.finish(why, executed)
	}
	if m["session"] != c.session || m["seq"] != q.Message["seq"] || m["request"] != q.ID {
		return c.unrelated("local.protocol")
	}
	c.pending = nil
	op := str(q.Message["op"])
	v := Verdict{Kind: k, Code: why, Reply: f}
	if reason := str(b["ncp.reason"]); name.MatchString(reason) && (k == "declined" || k == "rejected" && why == "refused" && op == "open") {
		v.Reason = reason
	}
	switch k {
	case "rejected":
		if op != "open" {
			return c.finish(why, "unknown")
		}
		v.Executed = "no"
	case "ended":
		executed := "unknown"
		switch why {
		case "result_too_large":
			executed = "yes"
		case "bad_frame", "shutdown":
			executed = "no"
		}
		return c.finish(why, executed)
	case "ok", "declined":
		if op == "open" && (k != "ok" || !c.opened(b)) {
			return c.finish("local.protocol", "unknown")
		}
		c.Seq = natural(m["seq"])
		c.ack = f.ID
		c.Ended = op == "close" && k == "ok"
		if k == "ok" {
			v.Executed = "yes"
		} else {
			v.Executed = "no"
		}
	}
	return v
}

// Exchange sends one request. After a timeout the caller must close both
// pipes, releasing any blocked I/O. No goroutine touches client state.
func (c *Client) Exchange(r io.Reader, w io.Writer, timeout time.Duration, op string, body any, arrays [][]byte) (Verdict, error) {
	if c.Lossy || timeout <= 0 {
		return Verdict{}, ErrUsage
	}
	q, err := c.Begin(op, body, arrays)
	if err != nil {
		return Verdict{}, err
	}
	type event struct {
		frame *Frame
		err   error
	}
	done := make(chan event, 1)
	timer := time.NewTimer(timeout)
	defer timer.Stop()
	go func(bound int) {
		if err := writeFrame(w, q); err != nil {
			done <- event{nil, err}
			return
		}
		f, err := Read(r, bound)
		done <- event{f, err}
	}(c.bound)
	select {
	case <-timer.C:
		return c.Timeout(), nil
	case e := <-done:
		if e.err != nil && !errors.Is(e.err, ErrFrame) {
			return c.Closed(), nil
		}
		return c.Receive(e.frame), nil
	}
}
