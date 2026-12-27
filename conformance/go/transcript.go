package witness

import (
	"bytes"
	"crypto/sha256"
	"fmt"
	"time"
	"unicode/utf8"
)

// Report covers one offline, unkeyed exchange transcript (not stream logs).
type Report struct {
	OK        bool       `json:"ok"`
	Version   int        `json:"version"`
	Closed    bool       `json:"closed"`
	Truncated bool       `json:"truncated"`
	ChainOK   *bool      `json:"chain_ok"`
	Sessions  []*Summary `json:"sessions"`
	Errors    []string   `json:"errors,omitempty"`
	Warnings  []string   `json:"warnings,omitempty"`
}
type Summary struct {
	Role     string `json:"role"`
	Requests int    `json:"requests"` // admissions, not attempts
	Declined int    `json:"declined"`
	Complete bool   `json:"complete"`
	Problems bool   `json:"problems"`
}

type audit struct {
	Report
	record   int
	sessions map[string]*history
	nonces   map[string]string // nonce -> identity of original opening response
}

func (a *audit) problem(what string) {
	a.Errors = append(a.Errors, fmt.Sprintf("record %d: %s", a.record, what))
}

func validHeader(h Object) bool {
	recorder, ok := h["recorder"].(string)
	started := str(h["started"])
	const layout = "2006-01-02T15:04:05.000000000Z"
	stamp, err := time.Parse(layout, started)
	return ok && utf8.RuneCountInString(recorder) <= 256 && str(h["implementation"]) != "" && err == nil && stamp.Format(layout) == started && h["chain"] == "sha256"
}

// CheckTranscript examines the whole file in memory. It deliberately rejects
// keyed logs and stream records as out of scope.
func CheckTranscript(p []byte) Report {
	a := audit{Report: Report{Sessions: []*Summary{}}, sessions: map[string]*history{}, nonces: map[string]string{}}
	if len(p) < 8 || string(p[:7]) != "NCPT\x00\x00\x00" || (p[7] != 1 && p[7] != 2) {
		a.problem("bad transcript magic")
		return a.Report
	}
	a.Version = int(p[7])
	var chain []byte
	tag := 0
	if a.Version == 2 {
		if len(p) < 12 {
			a.problem("missing header length")
			return a.Report
		}
		n := int(order.Uint32(p[8:]))
		if n > 4096 || n > len(p)-12 {
			a.problem("bad header length")
			return a.Report
		}
		h, err := parse(p[12 : 12+n])
		if err != nil || !validHeader(h) {
			a.problem("bad or unsupported header (requires sha256)")
			return a.Report
		}
		ok := true
		a.ChainOK = &ok
		sum := sha256.Sum256(p[:12+n])
		chain = sum[:]
		tag = len(chain)
		p = p[12+n:]
	} else {
		p = p[8:]
	}
	var prev uint64
	for len(p) > 0 {
		a.record++
		if a.Closed {
			a.problem("data after end")
			break
		}
		if len(p) < 13 {
			a.Truncated = true
			break
		}
		kind, stamp, n := p[0], order.Uint64(p[1:]), int(order.Uint32(p[9:]))
		if n > len(p)-13-tag {
			a.Truncated = true
			break
		}
		if stamp < prev {
			a.problem("decreasing time")
		}
		prev = stamp
		raw := p[13 : 13+n]
		if tag != 0 {
			d := raw[max(0, n-32):]
			if kind == 3 {
				d = order.AppendUint64(nil, uint64(a.record-1))
			}
			h := sha256.New()
			h.Write(chain)
			h.Write(p[:13])
			h.Write(d)
			chain = p[13+n : 13+n+tag]
			if !bytes.Equal(h.Sum(nil), chain) {
				*a.ChainOK = false
				a.problem("chain mismatch")
			}
		}
		switch kind {
		case 1, 2:
			a.observe(raw, kind == 1)
		case 3:
			a.Closed = true
			if n != 0 {
				a.problem("nonempty end")
			}
		default:
			a.problem("unknown record kind")
		}
		p = p[13+n+tag:]
	}
	if a.Truncated {
		a.problem("truncated record")
	} else if a.Version == 2 && !a.Closed {
		a.problem("missing end")
	}
	for _, h := range a.sessions {
		h.finish()
	}
	a.OK = len(a.Errors) == 0
	return a.Report
}
