//! Read the same owner recordings as the Python checker. Do not rebuild or
//! reinterpret frames here: both SDKs must verify the very same bytes.

#![forbid(unsafe_code)]

use std::error::Error;

fn main() -> Result<(), Box<dyn Error>> {
    for path in std::env::args_os().skip(1) {
        let report = ncp::transcript::verify(path, None)?;
        let [session] = report.sessions.as_slice() else {
            return Err("expected one session identifier in this fixture".into());
        };
        println!("{} {}", u8::from(report.ok()), u8::from(session.complete));
    }
    Ok(())
}
