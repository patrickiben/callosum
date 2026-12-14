use std::collections::{BTreeMap, HashMap, HashSet};
use std::sync::OnceLock;

use num_bigint::BigUint;
use num_traits::{One, ToPrimitive, Zero};
use regex::Regex;
use serde_json::{json, Value};

use crate::require;
use crate::util::{
    py_round, sha256_str, AppResult,
};

pub const VALID_MARKS: &[&str] = &["same", "connected", "no"];
pub const KNOWN_ANSWER_COUNT: usize = 8;

pub fn comparator_label(code: &str) -> Option<&'static str> {
    match code {
        "ra" => Some("Resource Allocation (2-hop)"),
        "aa" => Some("Adamic–Adar (2-hop)"),
        "ja" => Some("Neighborhood Jaccard (2-hop)"),
        "link_model" => Some("Fitted 5-fold Ridge Link Model"),
        _ => None,
    }
}

fn hash_pair(seed: &str, a: &str, b: &str) -> String {
    sha256_str(&format!("{}|{}|{}", seed, a, b))
}

#[derive(Debug, Clone)]
pub struct BlindItemInternal {
    pub code: String,
    pub order: String,
    pub arm: String,
    pub a: String,
    pub b: String,
    pub a_title: String,
    pub b_title: String,
    pub model: f64,
    pub tfidf: f64,
}

/// Exact discordant-arm construction (`match_blind.py::arms`).
pub fn build_arms(
    a_ids: &[String],
    b_ids: &[String],
    a_titles: &[String],
    b_titles: &[String],
    pairs: &[(usize, usize, f64, f64)],
    bar: f64,
    random_seed: &str,
    shuffle_seed: &str,
) -> AppResult<(Vec<BlindItemInternal>, Value)> {
    let k = pairs.iter().filter(|p| p.3 >= bar).count();
    let mut model_sorted = pairs.to_vec();
    model_sorted.sort_by(|p, q| {
        q.2.partial_cmp(&p.2)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a_ids[p.0].cmp(&a_ids[q.0]))
            .then_with(|| b_ids[p.1].cmp(&b_ids[q.1]))
    });
    let mset: HashSet<(usize, usize)> = model_sorted.iter().take(k).map(|p| (p.0, p.1)).collect();
    let tset: HashSet<(usize, usize)> = pairs
        .iter()
        .filter(|p| p.3 >= bar)
        .map(|p| (p.0, p.1))
        .collect();
    let by_key: HashMap<(usize, usize), (f64, f64)> =
        pairs.iter().map(|p| ((p.0, p.1), (p.2, p.3))).collect();

    let mut m_only: Vec<(usize, usize)> = mset.difference(&tset).copied().collect();
    m_only.sort_unstable();
    let mut t_only: Vec<(usize, usize)> = tset.difference(&mset).copied().collect();
    t_only.sort_unstable();

    let mut rest: Vec<&(usize, usize, f64, f64)> = pairs
        .iter()
        .filter(|p| !mset.contains(&(p.0, p.1)) && !tset.contains(&(p.0, p.1)))
        .collect();
    rest.sort_by_cached_key(|p| hash_pair(random_seed, &a_ids[p.0], &b_ids[p.1]));
    let r_arm: Vec<(usize, usize)> = rest
        .into_iter()
        .take(m_only.len())
        .map(|p| (p.0, p.1))
        .collect();

    let mut items = Vec::with_capacity(m_only.len() + t_only.len() + r_arm.len());
    for (arm, keys) in [("M", &m_only), ("T", &t_only), ("R", &r_arm)] {
        for &(i, j) in keys {
            let (ms, ts) = by_key[&(i, j)];
            let sh = hash_pair(shuffle_seed, &a_ids[i], &b_ids[j]);
            items.push(BlindItemInternal {
                code: sh[..8].to_string(),
                order: sh,
                arm: arm.to_string(),
                a: a_ids[i].clone(),
                b: b_ids[j].clone(),
                a_title: a_titles[i].clone(),
                b_title: b_titles[j].clone(),
                model: ms,
                tfidf: ts,
            });
        }
    }
    items.sort_by(|x, y| x.order.cmp(&y.order));
    let codes: HashSet<&str> = items.iter().map(|x| x.code.as_str()).collect();
    require!(
        codes.len() == items.len(),
        "STOP: two blinded items share an 8-hex code; choose a distinct shuffle_seed."
    );
    let counts = json!({
        "k": k,
        "on_both_lists": mset.intersection(&tset).count(),
        "model_only": m_only.len(),
        "tfidf_only": t_only.len(),
        "random": r_arm.len(),
    });
    Ok((items, counts))
}

fn big_binom(n: usize, k: usize) -> BigUint {
    if k > n {
        return BigUint::zero();
    }
    let k = k.min(n - k);
    let mut num = BigUint::one();
    for i in 0..k {
        num *= BigUint::from(n - i);
        num /= BigUint::from(i + 1);
    }
    num
}

/// Exact arbitrary-precision hypergeometric one-sided Fisher test (`match_blind.py::fisher_greater`).
pub fn fisher_greater(a: usize, n1: usize, c: usize, n2: usize) -> f64 {
    let t = a + c;
    let cap_n = n1 + n2;
    let hi = t.min(n1);
    let mut num = BigUint::zero();
    for x in a..=hi {
        if t >= x && (t - x) <= n2 {
            num += big_binom(n1, x) * big_binom(n2, t - x);
        }
    }
    let den = big_binom(cap_n, t);
    if den.is_zero() {
        return 1.0;
    }
    biguint_true_divide(&num, &den)
}

/// Exact IEEE-754 binary64 round-to-nearest-even division `num / den` matching CPython `int / int`.
fn biguint_true_divide(num: &BigUint, den: &BigUint) -> f64 {
    if num.is_zero() {
        return 0.0;
    }
    if num == den {
        return 1.0;
    }
    let nb = num.bits() as i64;
    let db = den.bits() as i64;
    // We want floor((num * 2^shift) / den) to have 54 or 55 bits so we can extract 53 mantissa bits + guard bit.
    let mut shift = 55 + db - nb;
    let (mut q, mut rem) = if shift >= 0 {
        let n_shifted = num << (shift as usize);
        (&n_shifted / den, &n_shifted % den)
    } else {
        let rshift = (-shift) as usize;
        let d_shifted = den << rshift;
        let mask = (BigUint::one() << rshift) - BigUint::one();
        let low_bits = num & &mask;
        let q0 = num / &d_shifted;
        let r0 = (num % &d_shifted) + if low_bits.is_zero() { BigUint::zero() } else { BigUint::one() };
        (q0, r0)
    };
    // Normalize q into [2^53, 2^54): 54 bits (top 53 are mantissa, bit 0 is round/guard bit)
    while q.bits() > 54 {
        let dropped = (&q & BigUint::one()) != BigUint::zero();
        q >>= 1usize;
        shift -= 1;
        if dropped && rem.is_zero() {
            rem = BigUint::one();
        }
    }
    while q.bits() < 54 {
        q <<= 1usize;
        rem <<= 1usize;
        if rem >= *den {
            q += BigUint::one();
            rem -= den;
        }
        shift += 1;
    }
    let q_u64 = q.to_u64().unwrap_or(0);
    let guard = (q_u64 & 1) != 0;
    let mut mant = q_u64 >> 1; // 53 bits in [2^52, 2^53)
    if guard && (!rem.is_zero() || (mant & 1) != 0) {
        mant += 1;
        if mant == (1u64 << 53) {
            mant >>= 1;
            shift -= 1;
        }
    }
    // Value is (2 * mant) * 2^(-shift) = (mant as f64) * 2^(1 - shift)
    let exp = 1 - shift;
    (mant as f64) * 2.0_f64.powi(exp as i32)
}

pub fn logistic_fit_1d(xs: &[f64], ys: &[u8], iters: usize) -> (Option<(f64, f64)>, Option<String>) {
    let uniq: HashSet<u8> = ys.iter().copied().collect();
    if uniq.len() < 2 {
        return (None, Some("all marks are the same".to_string()));
    }
    let mut xs0: Vec<f64> = xs.iter().zip(ys).filter(|(_, &y)| y == 0).map(|(&x, _)| x).collect();
    let mut xs1: Vec<f64> = xs.iter().zip(ys).filter(|(_, &y)| y == 1).map(|(&x, _)| x).collect();
    xs0.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    xs1.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    if *xs0.last().unwrap() < xs1[0] || *xs1.last().unwrap() < xs0[0] {
        return (
            None,
            Some("the marks separate perfectly by score, so no curve has a maximum likelihood".to_string()),
        );
    }
    let mut a = 0.0f64;
    let mut b = 0.0f64;
    for _ in 0..iters {
        let (mut g0, mut g1, mut h00, mut h01, mut h11) = (0.0, 0.0, 0.0, 0.0, 0.0);
        for (&x, &y) in xs.iter().zip(ys) {
            let p = 1.0 / (1.0 + (-(a + b * x)).exp());
            let w = p * (1.0 - p);
            let diff = (y as f64) - p;
            g0 += diff;
            g1 += diff * x;
            h00 += w;
            h01 += w * x;
            h11 += w * x * x;
        }
        let det = h00 * h11 - h01 * h01;
        if det <= 0.0 {
            return (None, Some("the fit has no unique answer".to_string()));
        }
        let da = (h11 * g0 - h01 * g1) / det;
        let db = (h00 * g1 - h01 * g0) / det;
        a += da;
        b += db;
        if da.abs() < 1e-12 && db.abs() < 1e-12 {
            return (Some((a, b)), None);
        }
    }
    (None, Some("the fit did not settle".to_string()))
}

pub fn parse_markdown_marks(text: &str) -> BTreeMap<String, Option<String>> {
    static ITEM_RE: OnceLock<Regex> = OnceLock::new();
    static CALL_RE: OnceLock<Regex> = OnceLock::new();
    static WORD_RE: OnceLock<Regex> = OnceLock::new();
    let item_re = ITEM_RE.get_or_init(|| Regex::new(r"(?m)^## Item (\d+) \[([0-9a-f]{8})\]\s*$").unwrap());
    let call_re = CALL_RE.get_or_init(|| Regex::new(r"(?mi)^\s*-?\s*\**Your call:\**\s*(.*)$").unwrap());
    let word_re = WORD_RE.get_or_init(|| Regex::new(r"[a-z]+").unwrap());

    let heads: Vec<(usize, usize, String)> = item_re
        .captures_iter(text)
        .map(|c| {
            let m0 = c.get(0).unwrap();
            (m0.start(), m0.end(), c.get(2).unwrap().as_str().to_string())
        })
        .collect();
    let mut out = BTreeMap::new();
    for (n, &(_, end, ref code)) in heads.iter().enumerate() {
        let next_start = heads.get(n + 1).map(|x| x.0).unwrap_or(text.len());
        let part = &text[end..next_start];
        let raw_call = call_re
            .captures(part)
            .and_then(|c| c.get(1))
            .map(|m| m.as_str().to_lowercase())
            .unwrap_or_default();
        let first_word = word_re.find(&raw_call).map(|m| m.as_str());
        let val = match first_word {
            None => None,
            Some("same") => Some("same".to_string()),
            Some(w) if w.starts_with("connect") => Some("connected".to_string()),
            Some("no" | "not") => Some("no".to_string()),
            Some(_) => Some("unclear".to_string()),
        };
        out.insert(code.clone(), val);
    }
    out
}

pub fn compare_arms(
    secret_key: &serde_json::Map<String, Value>,
    marks: &serde_json::Map<String, Value>,
    alpha: f64,
    min_marked: usize,
) -> Value {
    let mut res = serde_json::Map::new();
    for arm in ["M", "T", "R"] {
        let codes: Vec<&String> = secret_key
            .iter()
            .filter(|(_, v)| v["arm"].as_str() == Some(arm))
            .map(|(k, _)| k)
            .collect();
        let mut same = 0usize;
        let mut connected = 0usize;
        let mut no = 0usize;
        let mut unmarked = 0usize;
        let mut unclear = 0usize;
        for c in &codes {
            match marks.get(*c).and_then(Value::as_str) {
                Some("same") => same += 1,
                Some("connected") => connected += 1,
                Some("no") => no += 1,
                Some("unclear") => unclear += 1,
                _ => unmarked += 1,
            }
        }
        let yes = same + connected;
        let marked = yes + no;
        let share_yes = if marked > 0 {
            json!((yes as f64) / (marked as f64))
        } else {
            Value::Null
        };
        res.insert(
            arm.to_string(),
            json!({
                "items": codes.len(),
                "same": same,
                "connected": connected,
                "no": no,
                "unmarked": unmarked,
                "unclear": unclear,
                "yes": yes,
                "marked": marked,
                "share_yes": share_yes,
            }),
        );
    }
    let m_marked = res["M"]["marked"].as_u64().unwrap_or(0) as usize;
    let m_yes = res["M"]["yes"].as_u64().unwrap_or(0) as usize;
    let t_marked = res["T"]["marked"].as_u64().unwrap_or(0) as usize;
    let t_yes = res["T"]["yes"].as_u64().unwrap_or(0) as usize;

    if m_marked < min_marked || t_marked < min_marked {
        json!({
            "arms": res,
            "p_model_higher": Value::Null,
            "p_bar_higher": Value::Null,
            "alpha": alpha,
            "verdict": "not enough marks to say",
        })
    } else {
        let pm = fisher_greater(m_yes, m_marked, t_yes, t_marked);
        let pt = fisher_greater(t_yes, t_marked, m_yes, m_marked);
        let verdict = if pm <= alpha {
            "the model beats the TF-IDF bar on these marks"
        } else {
            "not shown: the model's share of yes is not higher than the bar's by the test (this is not 'no difference')"
        };
        json!({
            "arms": res,
            "p_model_higher": pm,
            "p_bar_higher": pt,
            "alpha": alpha,
            "verdict": verdict,
        })
    }
}

pub fn probability_curve(
    secret_key: &serde_json::Map<String, Value>,
    marks: &serde_json::Map<String, Value>,
    min_each: usize,
    cutoff: f64,
) -> Value {
    let mut pts: Vec<(f64, u8)> = Vec::new();
    for (c, v) in secret_key {
        let arm = v["arm"].as_str().unwrap_or("");
        if arm != "M" && arm != "R" {
            continue;
        }
        if let Some(mk) = marks.get(c).and_then(Value::as_str) {
            if VALID_MARKS.contains(&mk) {
                let y = u8::from(mk == "same" || mk == "connected");
                pts.push((v["model"].as_f64().unwrap_or(0.0), y));
            }
        }
    }
    let yes = pts.iter().filter(|(_, y)| *y == 1).count();
    let no = pts.len() - yes;
    if yes < min_each || no < min_each {
        return json!({
            "fitted_on": "marked items of arms M and R",
            "items": pts.len(),
            "yes": yes,
            "no": no,
            "curve": Value::Null,
            "why": format!("not enough marks for a curve (needs {} yes and {} no); no number is called a probability", min_each, min_each),
        });
    }
    let xs: Vec<f64> = pts.iter().map(|(x, _)| *x).collect();
    let ys: Vec<u8> = pts.iter().map(|(_, y)| *y).collect();
    let (fit, why) = logistic_fit_1d(&xs, &ys, 100);
    let Some((a, b)) = fit else {
        return json!({
            "fitted_on": "marked items of arms M and R",
            "items": pts.len(),
            "yes": yes,
            "no": no,
            "curve": Value::Null,
            "why": why,
        });
    };
    let prob = |s: f64| 1.0 / (1.0 + (-(a + b * s)).exp());
    pts.sort_by(|p, q| {
        p.0.partial_cmp(&q.0)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| p.1.cmp(&q.1))
    });
    let mut thirds = Vec::new();
    for q in 0..3 {
        let lo = q * pts.len() / 3;
        let hi = (q + 1) * pts.len() / 3;
        if hi > lo {
            let part = &pts[lo..hi];
            let share = part.iter().map(|(_, y)| *y as f64).sum::<f64>() / (part.len() as f64);
            let avg = part.iter().map(|(x, _)| prob(*x)).sum::<f64>() / (part.len() as f64);
            thirds.push(json!({
                "scores": [py_round(part[0].0, 4), py_round(part.last().unwrap().0, 4)],
                "items": part.len(),
                "share_yes_marked": py_round(share, 3),
                "curve_average": py_round(avg, 3),
            }));
        }
    }
    let mut at_map = serde_json::Map::new();
    for s in [0.80, 0.85, 0.90, 0.95] {
        at_map.insert(format!("{:.2}", s), json!(py_round(prob(s), 4)));
    }
    json!({
        "fitted_on": "marked items of arms M and R",
        "items": pts.len(),
        "yes": yes,
        "no": no,
        "curve": {
            "a": a,
            "b": b,
            "at_cutoff": py_round(prob(cutoff), 4),
            "at": at_map,
            "half_at": if b != 0.0 { json!(py_round(-a / b, 4)) } else { Value::Null },
            "check_by_thirds": thirds,
        }
    })
}


mod store;
pub use self::store::*;
