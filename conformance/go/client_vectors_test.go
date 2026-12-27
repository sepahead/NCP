package witness

import (
	"bytes"
	"fmt"
	"strings"
	"testing"
)

func clientEvent(t *testing.T, c *Client, s, bodies Object, param string) Verdict {
	if s["timeout"] == true {
		return c.Timeout()
	}
	if s["closed"] == true {
		return c.Closed()
	}
	q := c.pending
	r := obj(s["reply"])
	body, code := r["body"], r["code"]
	if body == "$code" {
		body = bodies[param]
	}
	if code == "$code" {
		code = param
	}
	m := Object{"ncp": 2, "session": c.session, "seq": q.Message["seq"], "request": q.ID, "outcome": r["outcome"], "code": code, "body": body}
	if has(r, "ncp") {
		m["ncp"] = r["ncp"]
	}
	to := str(s["to"])
	if to == "$code" {
		to = param
	}
	switch to {
	case "own":
	case "garbage":
		return c.Receive(nil)
	case "other_seq":
		m["seq"] = c.Seq + 2
	case "other_session":
		m["session"] = NewClient(Handshake).session
	case "other_request":
		m["request"] = strings.Repeat("0", 64)
	case "nameless", "nameless_bound":
		m["session"], m["seq"], m["request"] = nil, nil, nil
		if to == "nameless_bound" {
			b := obj(body)
			b["session"], b["kept"] = c.session, c.ack
		}
	default:
		t.Fatal(to)
	}
	return c.Receive(mustEncode(t, m, nil))
}
func TestClientVectors(t *testing.T) {
	v := vectors(t)
	expanded := 0
	for _, x := range v.Clients {
		expanded += max(1, len(x.Cases))
	}
	if len(v.Clients) != 21 || expanded != 51 {
		t.Fatalf("got %d client scripts, %d cases", len(v.Clients), expanded)
	}
	for _, x := range v.Clients {
		if len(x.Cases) == 0 {
			x.Cases = [][]string{{""}}
		}
		for _, params := range x.Cases {
			t.Run(fmt.Sprint(x.Name, "/", params[0]), func(t *testing.T) {
				c := NewClient(Handshake)
				c.Lossy, c.Retries = x.Lossy, x.Retries
				var first, pending []byte
				var ack any
				for i, s := range x.Steps {
					if do := str(s["do"]); do != "" {
						op := do
						if do == "call" {
							op = str(s["op"])
						}
						q, err := c.Begin(op, s["body"], nil)
						if s["expect"] == "usage" {
							if err != ErrUsage {
								t.Fatalf("%d: usage, got %v", i, err)
							}
							continue
						}
						if err != nil || s["expect"] != "sent" || !Request(q.Message) {
							t.Fatalf("%d: send: %v", i, err)
						}
						if i == 0 {
							first = bytes.Clone(q.Raw)
						}
						if s["same_as_first"] == true && !bytes.Equal(q.Raw, first) {
							t.Fatal("open changed")
						}
						if req := obj(s["request"]); req != nil && (q.Message["seq"] != number(req["seq"]) || req["ack"] == "last" && q.Message["ack"] != ack) {
							t.Fatal("sequence or ack")
						}
						pending = bytes.Clone(q.Raw)
						continue
					}
					got := clientEvent(t, c, s, x.Bodies, params[0])
					expect := obj(s["expect"])
					state := obj(s["state"])
					why, exec := str(expect["code"]), str(expect["executed"])
					if why == "$code" {
						why = params[0]
					}
					if exec == "$executed" {
						exec = params[1]
					}
					if got.Kind != expect["kind"] || got.Code != why || exec != "" && got.Executed != exec || got.Reason != str(expect["reason"]) {
						t.Fatalf("%d: got %+v, want %v", i, got, expect)
					}
					if c.Seq != number(state["seq"]) || c.Opened != state["opened"] || c.Ended != state["ended"] {
						t.Fatalf("%d: got %+v, want %v", i, c, state)
					}
					switch got.Kind {
					case "ignored", "resend":
						if c.pending == nil || !bytes.Equal(c.pending.Raw, pending) {
							t.Fatal("pending request changed")
						}
					case "ok", "declined":
						ack = got.Reply.ID
					}
				}
			})
		}
	}
}
