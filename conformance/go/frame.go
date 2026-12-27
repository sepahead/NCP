// Package witness implements a small NCP 2 exchange peer for conformance tests.
package witness

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"maps"
	"strconv"
	"strings"
	"unicode/utf8"
)

const (
	Handshake = 65536
	MaxBound  = 1 << 26
	maxJSON   = 1 << 20
	maxInt    = 1<<53 - 1
	magic     = "NCP\x02"
)

var ErrFrame = errors.New("bad frame")
var order = binary.BigEndian

type Object = map[string]any

// Treat a Frame as immutable. Arrays are views of Raw in attachment order.
type Frame struct {
	Raw     []byte
	Message Object
	ID      string
	Arrays  [][]byte
}

func str(v any) string            { s, _ := v.(string); return s }
func obj(v any) Object            { o, _ := v.(Object); return o }
func has(m Object, k string) bool { _, ok := m[k]; return ok }
func natural(v any) int {
	if n, ok := v.(int); ok && n >= 0 {
		return n
	}
	return -1
}

// encoding/json replaces lone surrogates with U+FFFD. Check the escapes first,
// skipping both bytes of an escaped backslash. Syntax is checked separately.
func paired(p []byte) bool {
	for i := 0; i < len(p); i++ {
		if p[i] != '\\' {
			continue
		}
		i++
		if p[i] != 'u' {
			continue
		}
		n, _ := strconv.ParseUint(string(p[i+1:i+5]), 16, 16)
		i += 4
		if n < 0xd800 || n > 0xdfff {
			continue
		}
		if n >= 0xdc00 || i+6 >= len(p) || string(p[i+1:i+3]) != `\u` {
			return false
		}
		n, _ = strconv.ParseUint(string(p[i+3:i+7]), 16, 16)
		if n < 0xdc00 || n > 0xdfff {
			return false
		}
		i += 6
	}
	return true
}

func parse(p []byte) (Object, error) {
	if !utf8.Valid(p) || !json.Valid(p) || !paired(p) {
		return nil, ErrFrame
	}
	d := json.NewDecoder(bytes.NewReader(p))
	d.UseNumber()
	v, err := value(d, 0)
	if err != nil || obj(v) == nil {
		return nil, ErrFrame
	}
	return obj(v), nil
}

// Keep integer and real tokens distinct even across an echo round trip.
func value(d *json.Decoder, depth int) (any, error) {
	t, err := d.Token()
	if err != nil {
		return nil, err
	}
	switch x := t.(type) {
	case json.Number:
		if strings.ContainsAny(string(x), ".eE") {
			_, err = x.Float64()
			return x, err
		}
		n, err := x.Int64()
		if err != nil || n > maxInt || n < -maxInt || x == "-0" {
			return nil, ErrFrame
		}
		return int(n), nil
	case json.Delim:
		if depth >= 64 {
			return nil, ErrFrame
		}
		if x == '{' {
			m := Object{}
			for d.More() {
				k, err := d.Token()
				if err != nil || has(m, str(k)) {
					return nil, ErrFrame
				}
				v, err := value(d, depth+1)
				if err != nil {
					return nil, err
				}
				m[str(k)] = v
			}
			_, err = d.Token()
			return m, err
		}
		a := []any{}
		for d.More() {
			v, err := value(d, depth+1)
			if err != nil {
				return nil, err
			}
			a = append(a, v)
		}
		_, err = d.Token()
		return a, err
	}
	return t, nil
}

func align(n int) int { return (n + 7) &^ 7 }
func lengths(p []byte, bound int) (j, total int, err error) {
	if len(p) < 12 || string(p[:4]) != magic {
		return 0, 0, ErrFrame
	}
	j = int(order.Uint32(p[4:]))
	total = 44 + j + int(order.Uint32(p[8:]))
	if j < 4 || j > maxJSON || (12+j)%8 != 0 || total > min(bound, MaxBound) {
		return 0, 0, ErrFrame
	}
	return j, total, nil
}

// Read consumes just one frame. No read-ahead past the header until lengths pass.
func Read(r io.Reader, bound int) (*Frame, error) {
	var header [12]byte
	if _, err := io.ReadFull(r, header[:]); err != nil {
		return nil, err
	}
	_, n, err := lengths(header[:], bound)
	if err != nil {
		return nil, err
	}
	p := make([]byte, n)
	copy(p, header[:])
	if _, err = io.ReadFull(r, p[12:]); err != nil {
		if err == io.EOF {
			err = io.ErrUnexpectedEOF
		}
		return nil, err
	}
	return Decode(p, bound)
}

func Decode(p []byte, bound int) (*Frame, error) {
	j, total, err := lengths(p, bound)
	if err != nil || total != len(p) {
		return nil, ErrFrame
	}
	end := total - sha256.Size
	sum := sha256.Sum256(p[:end])
	if !bytes.Equal(p[end:], sum[:]) {
		return nil, ErrFrame
	}
	text := bytes.TrimRight(p[12:12+j], " ")
	if j-len(text) > 7 || len(text) < 2 || text[0] != '{' || text[len(text)-1] != '}' {
		return nil, ErrFrame
	}
	m, err := parse(text)
	if err != nil {
		return nil, err
	}
	arrays, err := split(m, p[12+j:end])
	if err != nil {
		return nil, err
	}
	return &Frame{p, m, hex.EncodeToString(sum[:]), arrays}, nil
}

func split(m Object, p []byte) ([][]byte, error) {
	sizes, ok := m["att"].([]any)
	if (!ok && has(m, "att")) || len(sizes) > 1024 {
		return nil, ErrFrame
	}
	arrays := make([][]byte, len(sizes))
	end := 0
	for i, size := range sizes {
		start, n := align(end), natural(size)
		if n < 0 || n > len(p)-start {
			return nil, ErrFrame
		}
		for _, b := range p[end:start] {
			if b != 0 {
				return nil, ErrFrame
			}
		}
		end = start + n
		arrays[i] = p[start:end:end]
	}
	if end != len(p) {
		return nil, ErrFrame
	}
	seen := make([]bool, len(arrays))
	if !references(m, arrays, seen) {
		return nil, ErrFrame
	}
	for _, used := range seen {
		if !used {
			return nil, ErrFrame
		}
	}
	return arrays, nil
}

var width = map[string]int{"u8": 1, "i8": 1, "u16": 2, "i16": 2, "u32": 4, "i32": 4, "f32": 4, "u64": 8, "i64": 8, "f64": 8}

func references(v any, arrays [][]byte, seen []bool) bool {
	switch x := v.(type) {
	case []any:
		for _, child := range x {
			if !references(child, arrays, seen) {
				return false
			}
		}
	case Object:
		if !has(x, "ncp.array") {
			for _, child := range x {
				if !references(child, arrays, seen) {
					return false
				}
			}
			return true
		}
		a := obj(x["ncp.array"])
		idx := natural(a["att"])
		shape, ok := a["shape"].([]any)
		n := width[str(a["dtype"])]
		if len(x) != 1 || len(a) != 3 || idx < 0 || idx >= len(arrays) || seen[idx] || n == 0 || !ok || len(shape) > 32 {
			return false
		}
		seen[idx] = true
		// First check for zero anywhere, even after huge dimensions.
		for _, d := range shape {
			if natural(d) < 0 {
				return false
			}
			if d == 0 {
				n = 0
			}
		}
		if n != 0 {
			for _, d := range shape {
				if d.(int) > len(arrays[idx])/n {
					return false
				}
				n *= d.(int)
			}
		}
		return n == len(arrays[idx])
	}
	return true
}

type tooLarge struct{ json, size int }

func (*tooLarge) Error() string { return "frame too large" }

// Encode supplies att for nonempty arrays and checks its output with Decode.
// Use int for integers and json.Number with a fraction or exponent for reals.
func Encode(m Object, arrays [][]byte, bound int) (*Frame, error) {
	if m == nil || len(arrays) > 1024 {
		return nil, ErrFrame
	}
	a := 0
	if len(arrays) > 0 {
		sizes := make([]int, len(arrays))
		for i, p := range arrays {
			sizes[i] = len(p)
			a = align(a) + len(p)
		}
		m = maps.Clone(m)
		m["att"] = sizes
	}
	text, err := json.Marshal(m)
	if err != nil {
		return nil, err
	}
	j := align(12+len(text)) - 12
	n := 44 + j + a
	if j > maxJSON || n > min(bound, MaxBound) {
		return nil, &tooLarge{j, n}
	}
	p := make([]byte, n)
	copy(p, magic)
	order.PutUint32(p[4:], uint32(j))
	order.PutUint32(p[8:], uint32(a))
	copy(p[12:], text)
	for i := 12 + len(text); i < 12+j; i++ {
		p[i] = ' '
	}
	at := 12 + j
	for _, b := range arrays {
		at = align(at)
		at += copy(p[at:], b)
	}
	sum := sha256.Sum256(p[:at])
	copy(p[at:], sum[:])
	return Decode(p, bound)
}
