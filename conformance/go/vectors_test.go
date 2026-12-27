package witness

import (
	"bytes"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"maps"
	"math"
	"os"
	"reflect"
	"strings"
	"testing"
)

// Corpus adapters are confined to tests. The executables never load vectors.
type corpus struct {
	Revision          int
	Contract, Session string
	Identity          string `json:"contract_identity"`
	Frames            []struct {
		Name, Identity string
		Frame          any
		Bound          int
		Valid          bool
		Message        Object
		Arrays         []string
	}
	Messages []struct {
		Name, Kind, Frame string
		Valid             bool
	}
	Scenarios []struct {
		Name  string
		Steps []Object
	}
	Clients []struct {
		Name    string
		Lossy   bool
		Retries int
		Cases   [][]string
		Bodies  Object
		Steps   []Object
	}
	Transcripts []struct {
		Name, File, Key string
		Expect          Object
	}
}

func vectors(t *testing.T) corpus {
	t.Helper()
	path := os.Getenv("NCP_VECTORS")
	if path == "" {
		path = "../vectors.json"
	}
	f, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	var v corpus
	d := json.NewDecoder(f)
	d.UseNumber()
	if err = d.Decode(&v); err != nil {
		t.Fatal(err)
	}
	if v.Revision != 8 || v.Contract != Contract || v.Identity != contractID {
		t.Fatal("wrong revision or contract")
	}
	return v
}
func unhex(t *testing.T, s string) []byte {
	t.Helper()
	p, err := hex.DecodeString(s)
	if err != nil {
		t.Fatal(err)
	}
	return p
}
func number(x any) int {
	n, err := x.(json.Number).Int64()
	if err != nil {
		panic(err)
	}
	return int(n)
}
func expand(t *testing.T, v any) []byte {
	if s, ok := v.(string); ok {
		return unhex(t, s)
	}
	var raw []byte
	for _, part := range obj(v)["parts"].([]any) {
		pair := part.([]any)
		raw = append(raw, bytes.Repeat(unhex(t, str(pair[0])), number(pair[1]))...)
	}
	return raw
}
func TestFramesAndMessages(t *testing.T) {
	v := vectors(t)
	if len(v.Frames) != 64 || len(v.Messages) != 39 {
		t.Fatal("unexpected case counts")
	}
	for _, x := range v.Frames {
		t.Run(x.Name, func(t *testing.T) {
			p := expand(t, x.Frame)
			f, err := Decode(p, x.Bound)
			if (err == nil) != x.Valid {
				t.Fatalf("decode: %v, expected valid=%t", err, x.Valid)
			}
			if !x.Valid {
				return
			}
			if f.ID != x.Identity || len(f.Arrays) != len(x.Arrays) {
				t.Fatal("identity or array count")
			}
			for i, a := range x.Arrays {
				if !bytes.Equal(f.Arrays[i], unhex(t, a)) {
					t.Fatalf("attachment %d", i)
				}
			}
			if x.Message != nil {
				// Compare values, not exponent spellings. Test numeric kind separately.
				var actual, expected Object
				a, _ := json.Marshal(f.Message)
				b, _ := json.Marshal(x.Message)
				if json.Unmarshal(a, &actual) != nil || json.Unmarshal(b, &expected) != nil || !reflect.DeepEqual(actual, expected) {
					t.Fatal("message differs")
				}
			}
			g, err := Encode(f.Message, f.Arrays, x.Bound)
			if err != nil || !reflect.DeepEqual(f.Message, g.Message) || !reflect.DeepEqual(f.Arrays, g.Arrays) {
				t.Fatalf("round trip: %v", err)
			}
		})
	}
	check := map[string]func(Object) bool{"request": Request, "response": Response, "foreign": Foreign, "stream": Stream}
	for _, x := range v.Messages {
		t.Run(x.Name, func(t *testing.T) {
			f, err := Decode(unhex(t, x.Frame), Handshake)
			if err != nil {
				t.Fatal(err)
			}
			if check[x.Kind](f.Message) != x.Valid {
				t.Fatalf("expected valid=%t", x.Valid)
			}
		})
	}
}

func mustEncode(t *testing.T, m Object, a [][]byte) *Frame {
	t.Helper()
	q, err := Encode(m, a, Handshake)
	if err != nil {
		t.Fatal(err)
	}
	return q
}
func scenarioRequest(t *testing.T, s Object, session, last, stale string) *Frame {
	if s["session"] == "other" {
		session = NewClient(Handshake).session
	}
	ack := map[string]any{"none": nil, "last": last, "other": strings.Repeat("a", 64), "stale": stale}[str(s["ack"])]
	q := Object{"session": session, "seq": s["seq"], "op": s["op"], "body": s["body"], "ncp": 2, "ack": ack}
	if has(s, "ncp") {
		q["ncp"] = s["ncp"]
	}
	if open := obj(s["open"]); open != nil {
		b := Object{"application": application, "contract": contractID, "bound": Handshake}
		maps.Copy(b, open)
		delete(b, "extra")
		delete(b, "omit")
		maps.Copy(b, obj(open["extra"]))
		delete(b, str(open["omit"]))
		q["body"] = b
	}
	if drop, ok := s["drop"].([]any); ok {
		for _, k := range drop {
			delete(q, str(k))
		}
	}
	maps.Copy(q, obj(s["extra"]))
	var arrays [][]byte
	if a := obj(obj(s["body"])["v"]); has(a, "array") {
		dtype := str(a["array"])
		vals := a["values"].([]any)
		var data []byte
		for _, x := range vals {
			v, _ := x.(json.Number).Float64()
			switch dtype {
			case "f32":
				data = binary.LittleEndian.AppendUint32(data, math.Float32bits(float32(v)))
			case "f64":
				data = binary.LittleEndian.AppendUint64(data, math.Float64bits(v))
			default:
				t.Fatal(dtype)
			}
		}
		arrays = [][]byte{data}
		body := maps.Clone(obj(s["body"]))
		body["v"] = Object{"ncp.array": Object{"dtype": dtype, "shape": []int{len(vals)}, "att": 0}}
		q["body"] = body
	}
	return mustEncode(t, q, arrays)
}
func TestOwnerScenarios(t *testing.T) {
	v := vectors(t)
	replies, stops, resets := 0, 0, 0
	for _, x := range v.Scenarios {
		t.Run(x.Name, func(t *testing.T) {
			var owner Owner
			var last, stale string
			sent := make([]*Frame, len(x.Steps))
			received := make([]*Frame, len(x.Steps))
			for i, s := range x.Steps {
				if s["owner"] == "stopping" {
					owner = Owner{}
					owner.Stop()
					resets++
					continue
				}
				if s["stop"] == true {
					owner.Stop()
					stops++
					continue
				}
				if j, ok := s["repeat"]; ok {
					sent[i] = sent[number(j)]
				} else {
					sent[i] = scenarioRequest(t, s, v.Session, last, stale)
				}
				f, err := owner.Handle(sent[i])
				if err != nil {
					t.Fatalf("step %d: %v", i, err)
				}
				received[i] = f
				replies++
				m := f.Message
				want := s["expect"].([]any)
				b := obj(m["body"])
				if !Response(m) || m["session"] != sent[i].Message["session"] || m["seq"] != sent[i].Message["seq"] || m["request"] != sent[i].ID || m["outcome"] != want[0] || m["code"] != want[1] {
					t.Fatalf("step %d: got %v want %v", i, m, want)
				}
				if j, ok := s["repeat"]; ok && m["outcome"] != "rejected" && !bytes.Equal(f.Raw, received[number(j)].Raw) {
					t.Fatalf("step %d: reply bytes changed", i)
				}
				if has(s, "response_body") && !reflect.DeepEqual(b, s["response_body"]) {
					t.Fatalf("step %d: got body %v", i, b)
				}
				if has(s, "open_bound") && (b["bound"] != number(s["open_bound"]) || !reflect.DeepEqual(b["features"], s["open_features"])) {
					t.Fatal("negotiation")
				}
				if keys, ok := s["body_has"].([]any); ok {
					for _, k := range keys {
						if !has(b, str(k)) {
							t.Fatal(k)
						}
					}
				}
				if (want[0] == "ok" || want[0] == "declined" || want[0] == "ended" && owner.kept == f) && last != f.ID {
					stale, last = last, f.ID
				}
			}
		})
	}
	if len(v.Scenarios) != 10 || replies != 82 || stops != 1 || resets != 1 {
		t.Fatalf("got %d scenarios, %d replies, %d stops, %d replacements", len(v.Scenarios), replies, stops, resets)
	}
}
