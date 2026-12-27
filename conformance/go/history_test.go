package witness

import (
	"encoding/binary"
	"maps"
	"strings"
	"testing"
)

// Build small v1 logs to exercise exchange decisions independently of the
// v2 record chain (checked against the byte fixtures in transcript_test.go).
func legacyLog(frames ...*Frame) []byte {
	p := []byte("NCPT\x00\x00\x00\x01")
	for i, f := range frames {
		kind := byte(1)
		if Request(f.Message) {
			kind = 2
		}
		p = append(p, kind)
		p = binary.BigEndian.AppendUint64(p, uint64(i))
		p = binary.BigEndian.AppendUint32(p, uint32(len(f.Raw)))
		p = append(p, f.Raw...)
	}
	return p
}
func exchangeTrace(t *testing.T, session string) []*Frame {
	c := NewClient(Handshake)
	c.session = session
	var o Owner
	var trace []*Frame
	for _, op := range []string{"open", "ncp.ping", "close"} {
		q, err := c.Begin(op, nil, nil)
		if err != nil {
			t.Fatal(err)
		}
		f, err := o.Handle(q)
		if err != nil || c.Receive(f).Kind != "ok" {
			t.Fatal(op, err)
		}
		trace = append(trace, q, f)
	}
	return trace
}

// Brute force: try every distinct assignment of answers to earlier arrivals.
// A is a success (including duplicates); E is expiry on another connection.
func canMatch(events string, used int) bool {
	root := strings.IndexByte(events, 'O')
	for i, event := range events {
		if event != 'A' && event != 'E' {
			continue
		}
		for j := 0; j < i; j++ {
			if events[j] != 'Q' || used&(1<<j) != 0 || event == 'A' && j < root {
				continue
			}
			if canMatch(events[:i]+"-"+events[i+1:], used|1<<j) {
				return true
			}
		}
		return false
	}
	return true
}
func TestMatchingCopies(t *testing.T) {
	trace := exchangeTrace(t, NewClient(Handshake).session)
	frames := map[byte]*Frame{'O': trace[1], 'Q': trace[2], 'A': trace[3], 'E': end(trace[2], "session_expired")}
	count := 0
	var walk func(string, int, int, int)
	walk = func(events string, roots, copies, replies int) {
		if roots > 0 {
			walk(events+"O", roots-1, copies, replies)
		}
		if copies > 0 {
			walk(events+"Q", roots, copies-1, replies)
		}
		if replies > 0 {
			for _, r := range []string{"A", "E"} {
				walk(events+r, roots, copies, replies-1)
			}
		}
		if roots+copies+replies != 0 {
			return
		}
		log := []*Frame{trace[0]}
		for i := range events {
			log = append(log, frames[events[i]])
		}
		report := CheckTranscript(legacyLog(log...))
		count++
		if report.OK != canMatch(events, 0) {
			t.Fatalf("%s: %+v", events, report)
		}
	}
	walk("", 1, 3, 3)
	if count != 1120 {
		t.Fatal(count)
	}
}
func TestOpeningInterleavings(t *testing.T) {
	session := NewClient(Handshake).session
	a, b := exchangeTrace(t, session), exchangeTrace(t, session)
	if a[0].ID != b[0].ID || a[1].ID == b[1].ID {
		t.Fatal("expected repeated open but distinct openings")
	}
	count := 0
	var merge func([]*Frame, []*Frame, []*Frame)
	merge = func(prefix, x, y []*Frame) {
		if len(x) > 0 {
			merge(append(prefix, x[0]), x[1:], y)
		}
		if len(y) > 0 {
			merge(append(prefix, y[0]), x, y[1:])
		}
		if len(x)+len(y) != 0 {
			return
		}
		count++
		r := CheckTranscript(legacyLog(prefix...))
		if !r.OK || len(r.Sessions) != 1 || !r.Sessions[0].Complete || r.Sessions[0].Requests != 6 {
			t.Fatalf("%d: %+v", count, r)
		}
	}
	merge([]*Frame{a[0], b[0], b[1], a[1]}, a[2:], b[2:])
	if count != 70 {
		t.Fatal(count)
	}
	// A second ID is a separate session even within one file.
	c := exchangeTrace(t, NewClient(Handshake).session)
	r := CheckTranscript(legacyLog(append(a, c...)...))
	if !r.OK || len(r.Sessions) != 2 || !r.Sessions[0].Complete || !r.Sessions[1].Complete {
		t.Fatal(r)
	}
}

// The historical exception is per session identifier, not file-wide, and
// does not carry over to live decoding of the same open response.
func TestHistoricalOpening(t *testing.T) {
	var frames []*Frame
	for range 2 {
		c := NewClient(Handshake)
		q, err := c.Begin("open", nil, nil)
		if err != nil {
			t.Fatal(err)
		}
		var owner Owner
		reply, err := owner.Handle(q)
		if err != nil {
			t.Fatal(err)
		}
		body := maps.Clone(obj(reply.Message["body"]))
		delete(body, "nonce")
		legacy := small(q, "ok", nil, body)
		if v := c.Receive(legacy); v.Code != "local.protocol" || v.Executed != "unknown" || c.Opened {
			t.Fatal(v)
		}
		frames = append(frames, q, legacy, q, legacy)
	}
	r := CheckTranscript(legacyLog(frames...))
	if !r.OK || len(r.Sessions) != 2 || len(r.Warnings) != 2 {
		t.Fatalf("%+v", r)
	}
	for i, w := range r.Warnings {
		if !strings.Contains(w, "nonce") || !strings.Contains(w, str(frames[4*i].Message["session"])) {
			t.Fatal(w)
		}
	}
}
