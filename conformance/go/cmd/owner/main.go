package main

import (
	"flag"
	"log"
	"os"

	ncp "example.org/ncp/witness"
)

func main() {
	n := flag.Int("stop-after", -1, "send shutdown after this many responses; -1 for no local stop")
	flag.Parse()
	remaining := *n
	stop := func() bool {
		if remaining == 0 {
			return true
		}
		if remaining > 0 {
			remaining--
		}
		return false
	}
	if err := ncp.Serve(os.Stdin, os.Stdout, stop); err != nil {
		log.Fatal(err)
	}
}
