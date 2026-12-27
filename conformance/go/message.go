package witness

import "regexp"

var (
	uuid     = regexp.MustCompile(`^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$`)
	identity = regexp.MustCompile(`^[a-f0-9]{64}$`)
	nonce    = regexp.MustCompile(`^[a-f0-9]{32}$`)
	name     = regexp.MustCompile(`^[a-z][a-z0-9_.-]{0,63}$`)
	code     = regexp.MustCompile(`^[a-z_]{1,64}$`)
	stream   = regexp.MustCompile(`^[a-zA-Z0-9_./-]{1,256}$`)
)

func exact(m Object, keys ...string) bool {
	n := len(keys)
	if has(m, "att") {
		n++
	}
	if len(m) != n {
		return false
	}
	for _, k := range keys {
		if !has(m, k) {
			return false
		}
	}
	return true
}

func requestNames(m Object) bool {
	return natural(m["ncp"]) >= 0 && uuid.MatchString(str(m["session"])) && natural(m["seq"]) >= 0
}

// Foreign requests need only the three names, not the v2 request form.
func Foreign(m Object) bool { return requestNames(m) && m["ncp"] != 2 }
func Request(m Object) bool {
	return exact(m, "ncp", "session", "seq", "op", "ack", "body") && requestNames(m) && name.MatchString(str(m["op"])) && (m["ack"] == nil || identity.MatchString(str(m["ack"])))
}
func Response(m Object) bool {
	if !exact(m, "ncp", "session", "seq", "request", "outcome", "code", "body") || m["ncp"] != 2 {
		return false
	}
	outcome := str(m["outcome"])
	if m["session"] == nil {
		if m["seq"] != nil || m["request"] != nil || outcome != "ended" {
			return false
		}
	} else if !requestNames(m) || !identity.MatchString(str(m["request"])) {
		return false
	}
	switch outcome {
	case "ok":
		return m["code"] == nil
	case "declined", "rejected", "ended":
		return code.MatchString(str(m["code"])) && obj(m["body"]) != nil && !has(obj(m["body"]), "ncp.array")
	}
	return false
}
func Stream(m Object) bool {
	if !exact(m, "ncp", "stream", "seq", "prev", "contract", "body") || m["ncp"] != 2 || !stream.MatchString(str(m["stream"])) || !identity.MatchString(str(m["contract"])) {
		return false
	}
	seq := natural(m["seq"])
	return seq == 1 && m["prev"] == nil || seq > 1 && identity.MatchString(str(m["prev"]))
}
