// Command decoder reads bound/length/frame entries, not a live byte stream.
package main

import (
	"bufio"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"io"
	"log"
	"os"

	ncp "example.org/ncp/witness"
)

func inspect(p []byte, bound int) ncp.Object {
	f, err := ncp.Decode(p, bound)
	if err != nil {
		return ncp.Object{"ok": false}
	}
	m := f.Message
	arrays := make([]string, len(f.Arrays))
	for i, b := range f.Arrays {
		arrays[i] = hex.EncodeToString(b)
	}
	return ncp.Object{"ok": true, "message": m, "identity": f.ID, "arrays": arrays, "shapes": ncp.Object{"request": ncp.Request(m), "response": ncp.Response(m), "stream": ncp.Stream(m), "foreign": ncp.Foreign(m)}}
}
func run(r io.Reader, w io.Writer) error {
	out := json.NewEncoder(w)
	for {
		var h [8]byte
		if _, err := io.ReadFull(r, h[:]); err == io.EOF {
			return nil
		} else if err != nil {
			return err
		}
		bound, n := int(binary.BigEndian.Uint32(h[:])), int(binary.BigEndian.Uint32(h[4:]))
		var p []byte
		if n > min(bound, ncp.MaxBound) {
			if _, err := io.CopyN(io.Discard, r, int64(n)); err != nil {
				return err
			}
		} else {
			p = make([]byte, n)
			if _, err := io.ReadFull(r, p); err != nil {
				return err
			}
		}
		if err := out.Encode(inspect(p, bound)); err != nil {
			return err
		}
	}
}
func main() {
	if len(os.Args) != 2 {
		log.Fatal("usage: decoder CORPUS")
	}
	f, err := os.Open(os.Args[1])
	if err != nil {
		log.Fatal(err)
	}
	defer f.Close()
	out := bufio.NewWriter(os.Stdout)
	if err := run(bufio.NewReader(f), out); err != nil {
		log.Fatal(err)
	}
	if err := out.Flush(); err != nil {
		log.Fatal(err)
	}
}
