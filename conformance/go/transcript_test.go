package witness

import (
	"bytes"
	"encoding/json"
	"reflect"
	"testing"
)

func TestUnkeyedExchangeTranscripts(t *testing.T) {
	v := vectors(t)
	checked := 0
	for _, x := range v.Transcripts {
		if x.Key != "" {
			continue
		}
		raw := unhex(t, x.File)
		if bytes.Contains(raw, []byte(`"hmac-sha256"`)) {
			if CheckTranscript(raw).OK {
				t.Fatal("keyed transcript not supported")
			}
			continue
		}
		checked++
		t.Run(x.Name, func(t *testing.T) {
			r := CheckTranscript(raw)
			p, err := json.Marshal(r)
			if err != nil {
				t.Fatal(err)
			}
			d := json.NewDecoder(bytes.NewReader(p))
			d.UseNumber()
			var m Object
			if err = d.Decode(&m); err != nil {
				t.Fatal(err)
			}
			delete(m, "errors")
			// Diagnostics are additional to the corpus summary fields.
			if len(r.Warnings) > 0 && r.Version != 1 {
				t.Fatal("legacy warning outside v1")
			}
			delete(m, "warnings")
			if !reflect.DeepEqual(m, x.Expect) {
				t.Fatalf("got %s want %v", p, x.Expect)
			}
		})
	}
	if checked != 93 || len(v.Transcripts) != 97 {
		t.Fatalf("checked %d transcript summaries", checked)
	}
}
