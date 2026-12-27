// Command client writes requests on stdout and reads responses from stdin.
package main

import (
	"bytes"
	"encoding/binary"
	"flag"
	"fmt"
	"log"
	"math"
	"os"
	"reflect"
	"time"

	ncp "example.org/ncp/witness"
)

func main() {
	timeout := flag.Duration("timeout", 5*time.Second, "per-request deadline")
	flag.Parse()
	c := ncp.NewClient(1 << 20)
	call := func(op string, body any, arrays [][]byte, kind, code string) *ncp.Frame {
		v, err := c.Exchange(os.Stdin, os.Stdout, *timeout, op, body, arrays)
		if err != nil {
			log.Fatal(err)
		}
		fmt.Fprintf(os.Stderr, "%s: %s %s executed=%s\n", op, v.Kind, v.Code, v.Executed)
		if v.Kind != kind || v.Code != code {
			os.Exit(1)
		}
		return v.Reply
	}
	call("open", nil, nil, "ok", "")
	data := binary.LittleEndian.AppendUint64(nil, math.Float64bits(1.25))
	data = binary.LittleEndian.AppendUint64(data, math.Float64bits(-2))
	typed := ncp.Object{"n": 2, "v": ncp.Object{"ncp.array": ncp.Object{"dtype": "f64", "shape": []any{2}, "att": 0}}}
	f := call("typed", typed, [][]byte{data}, "ok", "")
	if !reflect.DeepEqual(f.Message["body"], ncp.Object{"echo": typed}) || len(f.Arrays) != 1 || !bytes.Equal(data, f.Arrays[0]) {
		log.Fatal("wrong typed echo")
	}
	call("step", ncp.Object{"conflict": true}, nil, "declined", "conflict")
	step := ncp.Object{"x": 7}
	f = call("step", step, nil, "ok", "")
	if !reflect.DeepEqual(f.Message["body"], ncp.Object{"echo": step}) {
		log.Fatal("wrong step echo")
	}
	call("ncp.ping", ncp.Object{}, nil, "ok", "")
	call("close", ncp.Object{}, nil, "ok", "")
}
