//! Fixed-support offline comparison. This binary is not linked to an NCP SDK.
#![forbid(unsafe_code)]

use pid_core::stable::categorical::discrete_sxpid2_averaged;
use pid_core::DiscreteMatRef;
use std::collections::HashMap;
use std::hint::black_box;
use std::io::{self, Read};
use std::time::Instant;

type Row = [usize; 5];
// Little-endian bits in order u, v, west, request, check.
const LOST: [usize; 4] = [3, 6, 8, 16];
const REPEATS: usize = 32;

fn intersections(rows: &[Row]) -> bool {
    let mut same = true;
    let mut seen = HashMap::with_capacity(rows.len());
    for (i, &a) in LOST.iter().enumerate() {
        for &b in &LOST[i..] {
            seen.clear();
            for row in rows {
                let key: Row =
                    std::array::from_fn(|j| if (a | b) & (1 << j) != 0 { 0 } else { row[j] });
                if let Some(old) = seen.insert(key, row[3]) {
                    same &= old == row[3];
                }
            }
        }
    }
    same
}

fn pairs(rows: &[Row]) -> bool {
    // No projection tables. Can two replacements cover the disagreement?
    let mut allowed = [false; 32];
    for (mask, entry) in allowed.iter_mut().enumerate() {
        *entry = LOST
            .iter()
            .any(|&a| LOST.iter().any(|&b| mask & !(a | b) == 0));
    }
    let mut same = true;
    for (i, x) in rows.iter().enumerate() {
        for y in &rows[..i] {
            let mut changed = 0;
            for j in 0..5 {
                changed |= usize::from(x[j] != y[j]) << j;
            }
            same &= x[3] == y[3] || !allowed[changed];
        }
    }
    same
}

fn two_lookups(rows: &[Row]) -> bool {
    // The two necessary intersections specialized to this route (Wrist.lean).
    let mut by_u = [[u8::MAX; 101]; 51];
    let mut by_w = [[u8::MAX; 101]; 11];
    let mut same = true;
    for &[u, _, w, q, c] in rows {
        for cell in [&mut by_u[u][c], &mut by_w[w][c]] {
            same &= *cell == u8::MAX || usize::from(*cell) == q;
            *cell = q as u8;
        }
    }
    same
}

fn pid(rows: &[Row], clean: bool) -> [f64; 4] {
    let mut x = Vec::with_capacity(rows.len());
    let mut y = Vec::with_capacity(rows.len());
    let mut t = Vec::with_capacity(rows.len());
    for &[u, v, w, q, c] in rows {
        x.push(if clean { q } else { 101 * u + c });
        y.push(if clean { 11 * u + v } else { 101 * w + c });
        t.push(q);
    }
    let column = |a| DiscreteMatRef::new(a, rows.len(), 1).expect("fixed column");
    let r = discrete_sxpid2_averaged(column(&x), column(&y), column(&t))
        .expect("finite categorical computation within default budget");
    [
        r.red.informative_nats(),
        r.red.misinformative_nats(),
        r.red.net_nats(),
        r.mi_s1s2_t,
    ]
}

fn measure<F: Fn(&[Row]) -> T, T>(f: F, rows: &[Row]) -> u128 {
    black_box(f(black_box(rows)));
    let start = Instant::now();
    for _ in 0..REPEATS {
        black_box(f(black_box(rows)));
    }
    start.elapsed().as_nanos()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let clock = std::env::args().nth(1).as_deref() == Some("time");
    let mut input = String::new();
    io::stdin().take(128_001).read_to_string(&mut input)?;
    if input.len() > 128_000 || input.lines().count() != 6 {
        return Err("expected six fixed tables".into());
    }
    for line in input.lines() {
        let mut words = line.split_ascii_whitespace();
        let name = words.next().ok_or("no code name")?;
        let mut rows = Vec::with_capacity(561);
        for u in 0..=50 {
            for v in 0..=10 {
                let q = (50 - u + 10 * v).min(100);
                let c = words.next().ok_or("short table")?.parse::<usize>()?;
                if c > 100 {
                    return Err("invalid label".into());
                }
                rows.push([u, v, v, q, c]);
            }
        }
        if words.next().is_some() {
            return Err("extra table data".into());
        }
        let reliable = intersections(&rows);
        if reliable != pairs(&rows) || reliable != two_lookups(&rows) {
            return Err("support decisions differ".into());
        }
        if clock {
            println!(
                "{name} {REPEATS} {} {} {} {}",
                measure(intersections, &rows),
                measure(pairs, &rows),
                measure(two_lookups, &rows),
                measure(|r| pid(r, false), &rows)
            );
        } else {
            print!("{name} {}", u8::from(reliable));
            for clean in [true, false] {
                for value in pid(&rows, clean) {
                    print!(" {value:.17e}");
                }
            }
            println!();
        }
    }
    Ok(())
}
