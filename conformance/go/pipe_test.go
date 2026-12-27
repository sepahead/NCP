package witness

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"io"
	"reflect"
	"strings"
	"testing"
	"testing/iotest"
	"time"
)

func TestPipe(t *testing.T) {
	fromClient, send := io.Pipe()
	recv, toClient := io.Pipe()
	defer fromClient.Close()
	defer toClient.Close()
	defer recv.Close()
	defer send.Close()
	done := make(chan error, 1)
	go func() { done <- Serve(iotest.OneByteReader(fromClient), toClient, nil) }()
	c := NewClient(MaxBound)
	call := func(op string, body any, a [][]byte, want string) Verdict {
		t.Helper()
		v, err := c.Exchange(recv, send, 2*time.Second, op, body, a)
		if err != nil || v.Kind != want {
			t.Fatalf("%s: %+v %v", op, v, err)
		}
		return v
	}
	call("open", nil, nil, "ok")
	if c.bound != Handshake {
		t.Fatal("negotiation")
	}
	if _, err := c.Begin("step", strings.Repeat("x", Handshake), nil); err == nil || c.pending != nil {
		t.Fatal("over-bound request")
	}
	data := [][]byte{{0, 0, 0, 0, 0, 0, 0xf0, 0x3f}}
	typed := Object{"n": 1, "v": Object{"ncp.array": Object{"dtype": "f64", "att": 0, "shape": []any{1}}}}
	f := call("typed", typed, data, "ok").Reply
	if !reflect.DeepEqual(obj(f.Message["body"])["echo"], typed) || !reflect.DeepEqual(f.Arrays, data) {
		t.Fatal("typed result")
	}
	v := call("step", Object{"conflict": true}, nil, "declined")
	if v.Executed != "no" || v.Reason != "conformance.busy" {
		t.Fatal(v)
	}
	f = call("step", json.Number("1.0"), nil, "ok").Reply
	if obj(f.Message["body"])["echo"] != json.Number("1.0") {
		t.Fatal("numeric kind changed")
	}
	call("close", nil, nil, "ok")
	send.Close()
	if err := <-done; err != nil || !c.Ended {
		t.Fatal(err)
	}
}

// Build the request and inspect the reply without the peer's frame codec.
func TestRawPipe(t *testing.T) {
	v := vectors(t)
	text := `{"seq":0, "session":"` + v.Session + `","op":"open","body":{"application":"conformance","bound":65536,"contract":"` + v.Identity + `"},"ncp":2,"ack":null}`
	for (12+len(text))%8 != 0 {
		text += " "
	}
	raw := binary.BigEndian.AppendUint32([]byte("NCP\x02"), uint32(len(text)))
	raw = append(raw, 0, 0, 0, 0)
	raw = append(raw, text...)
	sum := sha256.Sum256(raw)
	raw = append(raw, sum[:]...)
	var out bytes.Buffer
	// A duplicate must yield the identical nonce and identical response bytes.
	err := Serve(bytes.NewReader(bytes.Repeat(raw, 2)), &out, nil)
	if err != nil {
		t.Fatal(err)
	}
	p := bytes.Clone(out.Bytes())
	n := len(p) / 2
	if n < 48 || !bytes.Equal(p[:n], p[n:]) || string(p[:4]) != "NCP\x02" || int(binary.BigEndian.Uint32(p[4:])) != n-44 || binary.BigEndian.Uint32(p[8:]) != 0 {
		t.Fatal("unexpected reply framing or duplicate")
	}
	digest := sha256.Sum256(p[:n-32])
	if !bytes.Equal(digest[:], p[n-32:n]) {
		t.Fatal("reply digest")
	}
	var m Object
	if json.Unmarshal(p[12:n-32], &m) != nil || m["request"] != hex.EncodeToString(sum[:]) || m["outcome"] != "ok" || obj(m["body"])["contract"] != v.Identity {
		t.Fatal("reply naming")
	}
	out.Reset()
	if err = Serve(bytes.NewReader(raw), &out, nil); err != nil || bytes.Equal(out.Bytes(), p[:n]) {
		t.Fatal("opening reused")
	}
}

func TestNoticeAndHeaderBound(t *testing.T) {
	for _, code := range []string{"bad_frame", "shutdown"} {
		t.Run(code, func(t *testing.T) {
			c := NewClient(Handshake)
			open, _ := c.Begin("open", nil, nil)
			// Header declares a frame above the negotiated bound. Check that the
			// owner reads no bytes beyond it (and none of it on a pipe stop).
			in := bytes.NewBuffer(bytes.Clone(open.Raw))
			in.WriteString("NCP\x02\x00\x01\x00\x04\x00\x00\x00\x00more")
			var out bytes.Buffer
			if err := Serve(in, &out, func() bool { return code == "shutdown" && out.Len() != 0 }); err != nil {
				t.Fatal(err)
			}
			if code == "shutdown" && in.Len() != 16 || code == "bad_frame" && in.Len() != 4 {
				t.Fatal("read too far")
			}
			f, err := Read(&out, Handshake)
			if err != nil || c.Receive(f).Kind != "ok" {
				t.Fatal("open")
			}
			if _, err = c.Begin("step", nil, nil); err != nil {
				t.Fatal(err)
			}
			f, err = Read(&out, Handshake)
			if err != nil || out.Len() != 0 {
				t.Fatal("notice")
			}
			v := c.Receive(f)
			if v.Code != code || v.Executed != "no" || !c.Ended {
				t.Fatal(v)
			}
		})
	}
}

func TestUncertain(t *testing.T) {
	r, w := io.Pipe()
	defer r.Close()
	defer w.Close()
	for code, reader := range map[string]io.Reader{"local.timeout": r, "local.closed": bytes.NewReader(nil), "local.bad_frame": strings.NewReader("not a header")} {
		c := NewClient(Handshake)
		v, err := c.Exchange(reader, io.Discard, 100*time.Millisecond, "open", nil, nil)
		if err != nil || v.Code != code || v.Executed != "unknown" || !c.Ended {
			t.Fatalf("want %s, got %+v %v", code, v, err)
		}
	}
}

// A valid request can become too deep when the handler adds the echo wrapper.
// Failure to encode the result must not restore the pre-admission state.
func TestResultEncodingFailure(t *testing.T) {
	c := NewClient(Handshake)
	var o Owner
	q, err := c.Begin("open", nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	f, err := o.Handle(q)
	if err != nil || c.Receive(f).Kind != "ok" {
		t.Fatal(err)
	}
	var body any
	for range 63 {
		body = []any{body}
	}
	q, err = c.Begin("step", body, nil)
	if err != nil {
		t.Fatal(err)
	}
	f, err = o.Handle(q)
	if err != nil {
		t.Fatal(err)
	}
	v := c.Receive(f)
	if v.Code != "owner_failure" || v.Executed != "unknown" || !o.ended || o.high != 1 {
		t.Fatal(v)
	}
	repeat, err := o.Handle(q)
	if err != nil || !bytes.Equal(repeat.Raw, f.Raw) {
		t.Fatal("terminal reply not retained")
	}
}

func TestNamedReplyVersion(t *testing.T) {
	for _, version := range []int{0, 3} {
		c := NewClient(Handshake)
		q, err := c.Begin("open", nil, nil)
		if err != nil {
			t.Fatal(err)
		}
		f := mustEncode(t, Object{"ncp": version, "session": c.session, "seq": 0, "request": q.ID, "outcome": "ended", "code": "shutdown", "body": Object{}}, nil)
		v := c.Receive(f)
		if v.Code != "local.protocol" || v.Executed != "unknown" || !c.Ended {
			t.Fatal(v)
		}
	}
}
