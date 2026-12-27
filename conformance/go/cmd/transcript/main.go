package main

import (
	"encoding/json"
	"log"
	"os"

	ncp "example.org/ncp/witness"
)

func main() {
	if len(os.Args) != 2 {
		log.Fatal("usage: transcript FILE")
	}
	p, err := os.ReadFile(os.Args[1])
	if err != nil {
		log.Fatal(err)
	}
	report := ncp.CheckTranscript(p)
	if err := json.NewEncoder(os.Stdout).Encode(report); err != nil {
		log.Fatal(err)
	}
	if !report.OK {
		os.Exit(1)
	}
}
