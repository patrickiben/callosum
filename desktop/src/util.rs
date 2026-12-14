use std::collections::HashSet;
use std::fmt;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};

use chrono::{Local, SecondsFormat, Utc};
use num_bigint::BigUint;
use num_traits::{One, Zero};
use rand::RngCore;
use serde_json::Value;
use sha2::{Digest, Sha256};
use unicode_normalization::char::is_combining_mark;
use unicode_normalization::UnicodeNormalization;

#[derive(Debug, Clone)]
pub enum AppError {
    Input(String),
    Forbidden(String),
    Internal(String),
}

impl AppError {
    pub fn input<S: Into<String>>(msg: S) -> Self {
        Self::Input(msg.into())
    }
    pub fn forbidden<S: Into<String>>(msg: S) -> Self {
        Self::Forbidden(msg.into())
    }
    pub fn internal<S: Into<String>>(msg: S) -> Self {
        Self::Internal(msg.into())
    }
    pub fn status_code(&self) -> u16 {
        match self {
            Self::Input(_) => 400,
            Self::Forbidden(_) => 403,
            Self::Internal(_) => 500,
        }
    }
    pub fn message(&self) -> &str {
        match self {
            Self::Input(m) | Self::Forbidden(m) | Self::Internal(m) => m,
        }
    }
}

impl fmt::Display for AppError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.message())
    }
}

impl std::error::Error for AppError {}

impl From<std::io::Error> for AppError {
    fn from(err: std::io::Error) -> Self {
        Self::Input(err.to_string())
    }
}

impl From<serde_json::Error> for AppError {
    fn from(err: serde_json::Error) -> Self {
        Self::Input(err.to_string())
    }
}

pub type AppResult<T> = Result<T, AppError>;

#[macro_export]
macro_rules! require {
    ($cond:expr, $($arg:tt)+) => {
        if !($cond) {
            return Err($crate::util::AppError::input(format!($($arg)+)));
        }
    };
}

pub fn sha256_bytes(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    format!("{:x}", hasher.finalize())
}

pub fn sha256_str(s: &str) -> String {
    sha256_bytes(s.as_bytes())
}

pub fn uid_hex8() -> String {
    let mut buf = [0u8; 8];
    rand::thread_rng().fill_bytes(&mut buf);
    buf.iter().map(|b| format!("{:02x}", b)).collect()
}

pub fn token_hex32() -> String {
    let mut buf = [0u8; 32];
    rand::thread_rng().fill_bytes(&mut buf);
    buf.iter().map(|b| format!("{:02x}", b)).collect()
}

pub fn now_iso() -> String {
    Local::now().to_rfc3339_opts(SecondsFormat::Secs, false)
}

pub fn now_utc_z() -> String {
    Utc::now().format("%Y-%m-%dT%H:%M:%SZ").to_string()
}

pub fn now_stamp_compact() -> String {
    Utc::now().format("%Y%m%dT%H%M%SZ").to_string()
}

pub fn today_iso() -> String {
    Local::now().format("%Y-%m-%d").to_string()
}

pub fn clean_str(val: &str, limit: usize) -> AppResult<String> {
    require!(
        val.chars().count() <= limit && !val.contains('\0'),
        "Use text up to {} characters.",
        limit
    );
    Ok(val.to_string())
}

pub fn clean_json_str(v: Option<&Value>, limit: usize) -> AppResult<String> {
    match v {
        None | Some(Value::Null) => Ok(String::new()),
        Some(Value::String(s)) => clean_str(s, limit),
        _ => Err(AppError::input(format!(
            "Use text up to {} characters.",
            limit
        ))),
    }
}

pub fn nfc(s: &str) -> String {
    s.nfc().collect()
}

pub fn nfkc(s: &str) -> String {
    s.nfkc().collect()
}

pub fn strip_accents(s: &str) -> String {
    let stripped: String = s.nfkd().filter(|c| !is_combining_mark(*c)).collect();
    stripped.nfc().collect()
}

pub fn casefold(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            'ß' | 'ẞ' => out.push_str("ss"),
            'ς' => out.push('σ'),
            'µ' => out.push('μ'),
            _ => {
                for lc in c.to_lowercase() {
                    out.push(lc);
                }
            }
        }
    }
    out
}

pub fn expand_tilde(raw: &str) -> PathBuf {
    let trimmed = raw.trim();
    if trimmed == "~" {
        return PathBuf::from(std::env::var("HOME").unwrap_or_default());
    }
    if let Some(rest) = trimmed.strip_prefix("~/") {
        return PathBuf::from(std::env::var("HOME").unwrap_or_default()).join(rest);
    }
    PathBuf::from(trimmed)
}

/// Exact IEEE-754 binary64 round-half-to-even matching CPython `round(x, ndigits)` on 100% of finite floats.
pub fn py_round(x: f64, digits: i32) -> f64 {
    if !x.is_finite() {
        return x;
    }
    let neg = x.is_sign_negative();
    let ax = x.abs();
    if ax == 0.0 {
        return if neg { -0.0 } else { 0.0 };
    }
    let bits = ax.to_bits();
    let raw_exp = ((bits >> 52) & 0x7ff) as i32;
    let frac = bits & ((1u64 << 52) - 1);
    let (mant, exp2): (u64, i32) = if raw_exp == 0 {
        // Subnormal: frac * 2^(-1074)
        (frac, -1074)
    } else {
        // Normal: (2^52 + frac) * 2^(raw_exp - 1023 - 52)
        ((1u64 << 52) | frac, raw_exp - 1075)
    };

    // Exact rational value of |x| * 10^digits = num / den
    let mut num = BigUint::from(mant);
    let mut den = BigUint::one();
    if exp2 >= 0 {
        num <<= exp2 as usize;
    } else {
        den <<= (-exp2) as usize;
    }
    let ten = BigUint::from(10u32);
    if digits >= 0 {
        num *= ten.pow(digits as u32);
    } else {
        den *= ten.pow((-digits) as u32);
    }

    let mut q = &num / &den;
    let r = &num % &den;
    let twice_r = &r << 1usize;
    let round_up = match twice_r.cmp(&den) {
        std::cmp::Ordering::Greater => true,
        std::cmp::Ordering::Less => false,
        std::cmp::Ordering::Equal => (&q & BigUint::one()) != BigUint::zero(),
    };
    if round_up {
        q += BigUint::one();
    }
    if q.is_zero() {
        return if neg { -0.0 } else { 0.0 };
    }
    let s = q.to_str_radix(10);
    let dec_str = if digits > 0 {
        let d = digits as usize;
        if s.len() <= d {
            format!("0.{}{}", "0".repeat(d - s.len()), s)
        } else {
            let split = s.len() - d;
            format!("{}.{}", &s[..split], &s[split..])
        }
    } else if digits == 0 {
        s
    } else {
        format!("{}{}", s, "0".repeat((-digits) as usize))
    };
    let val = dec_str.parse::<f64>().unwrap_or(ax);
    if neg { -val } else { val }
}

/// Exact Shewchuk floating-point expansion sum matching CPython `math.fsum` / `statistics.fmean`
/// and CPython 3.12+ compensated `sum()` on IEEE-754 `f64` sequences.
pub fn py_fsum<I: IntoIterator<Item = f64>>(iter: I) -> f64 {
    let mut partials: Vec<f64> = Vec::with_capacity(16);
    for mut x in iter {
        let mut i = 0usize;
        for j in 0..partials.len() {
            let mut y = partials[j];
            if x.abs() < y.abs() {
                std::mem::swap(&mut x, &mut y);
            }
            let hi = x + y;
            let yr = hi - x;
            let lo = y - yr;
            if lo != 0.0 {
                partials[i] = lo;
                i += 1;
            }
            x = hi;
        }
        partials.truncate(i);
        if x != 0.0 {
            partials.push(x);
        }
    }
    let mut n = partials.len();
    if n == 0 {
        return 0.0;
    }
    let mut hi = partials[n - 1];
    n -= 1;
    let mut lo = 0.0f64;
    while n > 0 {
        let x = hi;
        let y = partials[n - 1];
        n -= 1;
        hi = x + y;
        let yr = hi - x;
        lo = y - yr;
        if lo != 0.0 {
            break;
        }
    }
    if n > 0 && ((lo < 0.0 && partials[n - 1] < 0.0) || (lo > 0.0 && partials[n - 1] > 0.0)) {
        let y = lo * 2.0;
        let x = hi + y;
        let yr = x - hi;
        if y == yr {
            hi = x;
        }
    }
    hi
}

pub fn py_fmean(vals: &[f64]) -> f64 {
    if vals.is_empty() {
        0.0
    } else {
        py_fsum(vals.iter().copied()) / (vals.len() as f64)
    }
}

pub fn atomic_write(path: &Path, contents: &[u8]) -> AppResult<()> {
    atomic_write_mode(path, contents, 0o600)
}

pub fn atomic_write_mode(path: &Path, contents: &[u8], mode: u32) -> AppResult<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let parent = path.parent().unwrap_or_else(|| Path::new("."));
    let tmp = parent.join(format!(".writing-{}-{}", std::process::id(), uid_hex8()));
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(mode)
        .open(&tmp)?;
    if let Err(e) = file.write_all(contents).and_then(|_| file.sync_all()) {
        let _ = fs::remove_file(&tmp);
        return Err(AppError::from(e));
    }
    drop(file);
    if let Err(e) = fs::rename(&tmp, path) {
        let _ = fs::remove_file(&tmp);
        return Err(AppError::from(e));
    }
    Ok(())
}

pub fn save_json_pretty(path: &Path, val: &Value) -> AppResult<()> {
    let mut s = serde_json::to_string_pretty(val)?;
    s.push('\n');
    atomic_write(path, s.as_bytes())
}

pub fn read_json_or(path: &Path, fallback: Value) -> AppResult<Value> {
    if !path.is_file() {
        return Ok(fallback);
    }
    let raw = fs::read_to_string(path)?;
    Ok(serde_json::from_str(&raw)?)
}

pub fn ensure_private_dir(path: &Path) -> AppResult<()> {
    fs::create_dir_all(path)?;
    let _ = fs::set_permissions(path, fs::Permissions::from_mode(0o700));
    Ok(())
}

/// Canonical JSON serialization matching Python `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)`.
pub fn canonical_json_string(val: &Value) -> AppResult<String> {
    let mut out = String::new();
    write_canonical_value(val, &mut out)?;
    Ok(out)
}

pub fn canonical_json_bytes(val: &Value) -> AppResult<Vec<u8>> {
    Ok(canonical_json_string(val)?.into_bytes())
}

pub fn canonical_sha256(val: &Value) -> AppResult<String> {
    Ok(sha256_bytes(&canonical_json_bytes(val)?))
}

/// Format an IEEE-754 `f64` identically to CPython `repr(float)` / `json.dumps(float)`
/// (`Python/dtoa.c::format_float_short`: fixed point for `-4 <= exp < 16`, scientific with
/// explicit sign and >=2-digit exponent `e-06` / `e+16` outside `[-4, 16)`).
pub fn py_format_float(f: f64) -> String {
    if f == 0.0 {
        return if f.is_sign_negative() {
            "-0.0".to_string()
        } else {
            "0.0".to_string()
        };
    }
    let neg = f.is_sign_negative();
    let raw = serde_json::to_string(&f.abs()).unwrap_or_else(|_| f.abs().to_string());
    let (mant_str, exp_part): (&str, i32) = if let Some(idx) = raw.find(['e', 'E']) {
        (&raw[..idx], raw[(idx + 1)..].parse::<i32>().unwrap_or(0))
    } else {
        (&raw, 0)
    };
    let (int_part, frac_part) = if let Some(dot) = mant_str.find('.') {
        (&mant_str[..dot], &mant_str[(dot + 1)..])
    } else {
        (mant_str, "")
    };
    let mut digits = String::with_capacity(int_part.len() + frac_part.len());
    digits.push_str(int_part);
    digits.push_str(frac_part);
    let mut raw_exp = exp_part - (frac_part.len() as i32);

    let trimmed_lead = digits.trim_start_matches('0');
    let mut sig = trimmed_lead.to_string();
    while sig.len() > 1 && sig.ends_with('0') {
        sig.pop();
        raw_exp += 1;
    }
    if sig.is_empty() {
        return if neg { "-0.0".to_string() } else { "0.0".to_string() };
    }
    let sci_exp = raw_exp + (sig.len() as i32) - 1;

    let mut body = String::with_capacity(sig.len() + 8);
    if neg {
        body.push('-');
    }
    if (-4..16).contains(&sci_exp) {
        if sci_exp < 0 {
            body.push_str("0.");
            for _ in 0..((-sci_exp - 1) as usize) {
                body.push('0');
            }
            body.push_str(&sig);
        } else {
            let split = (sci_exp as usize) + 1;
            if split >= sig.len() {
                body.push_str(&sig);
                for _ in 0..(split - sig.len()) {
                    body.push('0');
                }
                body.push_str(".0");
            } else {
                body.push_str(&sig[..split]);
                body.push('.');
                body.push_str(&sig[split..]);
            }
        }
    } else {
        if sig.len() == 1 {
            body.push_str(&sig);
        } else {
            body.push_str(&sig[..1]);
            body.push('.');
            body.push_str(&sig[1..]);
        }
        if sci_exp >= 0 {
            body.push_str(&format!("e+{:02}", sci_exp));
        } else {
            body.push_str(&format!("e-{:02}", -sci_exp));
        }
    }
    body
}

fn write_canonical_value(val: &Value, out: &mut String) -> AppResult<()> {
    match val {
        Value::Null => out.push_str("null"),
        Value::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Value::Number(n) => {
            if let Some(i) = n.as_i64() {
                out.push_str(&i.to_string());
            } else if let Some(u) = n.as_u64() {
                out.push_str(&u.to_string());
            } else if let Some(f) = n.as_f64() {
                require!(f.is_finite(), "Non-finite number rejected in canonical JSON.");
                out.push_str(&py_format_float(f));
            } else {
                out.push_str(&n.to_string());
            }
        }
        Value::String(s) => {
            out.push_str(&serde_json::to_string(s)?);
        }
        Value::Array(arr) => {
            out.push('[');
            for (idx, item) in arr.iter().enumerate() {
                if idx > 0 {
                    out.push(',');
                }
                write_canonical_value(item, out)?;
            }
            out.push(']');
        }
        Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort();
            out.push('{');
            for (idx, k) in keys.iter().enumerate() {
                if idx > 0 {
                    out.push(',');
                }
                out.push_str(&serde_json::to_string(k)?);
                out.push(':');
                write_canonical_value(&map[*k], out)?;
            }
            out.push('}');
        }
    }
    Ok(())
}

/// Exact CPython `random.Random` MT19937 PRNG so permutation tests (`random.Random(1).sample(...)`) match bit-for-bit.
pub struct PyMt19937 {
    mt: [u32; 624],
    index: usize,
}

impl PyMt19937 {
    pub fn from_py_uint(seed: u32) -> Self {
        Self::init_by_array(&[seed])
    }

    pub fn init_by_array(init_key: &[u32]) -> Self {
        let mut s = Self {
            mt: [0u32; 624],
            index: 624,
        };
        s.mt[0] = 19650218;
        for i in 1..624 {
            let prev = s.mt[i - 1];
            s.mt[i] = 1812433253u32
                .wrapping_mul(prev ^ (prev >> 30))
                .wrapping_add(i as u32);
        }
        let mut i = 1usize;
        let mut j = 0usize;
        let k_max = 624.max(init_key.len());
        for _ in 0..k_max {
            let prev = s.mt[i - 1];
            s.mt[i] = (s.mt[i] ^ ((prev ^ (prev >> 30)).wrapping_mul(1664525)))
                .wrapping_add(init_key[j])
                .wrapping_add(j as u32);
            i += 1;
            j += 1;
            if i >= 624 {
                s.mt[0] = s.mt[623];
                i = 1;
            }
            if j >= init_key.len() {
                j = 0;
            }
        }
        for _ in 0..623 {
            let prev = s.mt[i - 1];
            s.mt[i] = (s.mt[i] ^ ((prev ^ (prev >> 30)).wrapping_mul(1566083941)))
                .wrapping_sub(i as u32);
            i += 1;
            if i >= 624 {
                s.mt[0] = s.mt[623];
                i = 1;
            }
        }
        s.mt[0] = 0x8000_0000;
        s
    }

    pub fn genrand_uint32(&mut self) -> u32 {
        const MAG01: [u32; 2] = [0x0, 0x9908_b0df];
        if self.index >= 624 {
            for kk in 0..(624 - 397) {
                let y = (self.mt[kk] & 0x8000_0000) | (self.mt[kk + 1] & 0x7fff_ffff);
                self.mt[kk] = self.mt[kk + 397] ^ (y >> 1) ^ MAG01[(y & 1) as usize];
            }
            for kk in (624 - 397)..623 {
                let y = (self.mt[kk] & 0x8000_0000) | (self.mt[kk + 1] & 0x7fff_ffff);
                self.mt[kk] = self.mt[kk - 227] ^ (y >> 1) ^ MAG01[(y & 1) as usize];
            }
            let y = (self.mt[623] & 0x8000_0000) | (self.mt[0] & 0x7fff_ffff);
            self.mt[623] = self.mt[396] ^ (y >> 1) ^ MAG01[(y & 1) as usize];
            self.index = 0;
        }
        let mut y = self.mt[self.index];
        self.index += 1;
        y ^= y >> 11;
        y ^= (y << 7) & 0x9d2c_5680;
        y ^= (y << 15) & 0xefc6_0000;
        y ^= y >> 18;
        y
    }

    pub fn getrandbits(&mut self, k: u32) -> u64 {
        if k == 0 {
            return 0;
        }
        if k <= 32 {
            return (self.genrand_uint32() >> (32 - k)) as u64;
        }
        let low = self.genrand_uint32() as u64;
        let high = (self.genrand_uint32() >> (64 - k)) as u64;
        (high << 32) | low
    }

    pub fn randbelow(&mut self, n: usize) -> usize {
        if n <= 1 {
            if n == 1 {
                // CPython _randbelow_with_getrandbits(1): bit_length = 1
                loop {
                    let r = self.getrandbits(1);
                    if r < 1 {
                        return 0;
                    }
                }
            }
            return 0;
        }
        let bits = usize::BITS - n.leading_zeros();
        loop {
            let r = self.getrandbits(bits) as usize;
            if r < n {
                return r;
            }
        }
    }

    pub fn sample_range(&mut self, n: usize, k: usize) -> Vec<usize> {
        let mut setsize = 21usize;
        if k > 5 {
            let exp = ((k as f64 * 3.0).log(4.0)).ceil() as u32;
            setsize += 4usize.pow(exp);
        }
        let mut result = vec![0usize; k];
        if n <= setsize {
            let mut pool: Vec<usize> = (0..n).collect();
            for i in 0..k {
                let j = self.randbelow(n - i);
                result[i] = pool[j];
                pool[j] = pool[n - i - 1];
            }
        } else {
            let mut selected = HashSet::with_capacity(k * 2);
            for i in 0..k {
                let mut j = self.randbelow(n);
                while selected.contains(&j) {
                    j = self.randbelow(n);
                }
                selected.insert(j);
                result[i] = j;
            }
        }
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn test_py_mt19937_matches_cpython_exact_vectors() {
        let mut rng = PyMt19937::from_py_uint(1);
        assert_eq!(rng.sample_range(10, 4), vec![2, 1, 4, 0]);
        assert_eq!(
            rng.sample_range(26, 11),
            vec![15, 24, 14, 25, 20, 12, 6, 3, 22, 0, 21]
        );
        assert_eq!(rng.sample_range(26, 3), vec![13, 19, 24]);
    }

    #[test]
    fn test_canonical_json_sorts_keys() {
        let v = json!({"b": 1, "a": {"z": true, "m": "hi"}});
        assert_eq!(
            canonical_json_string(&v).unwrap(),
            r#"{"a":{"m":"hi","z":true},"b":1}"#
        );
    }

    #[test]
    fn test_bankers_rounding() {
        assert_eq!(py_round(2.5, 0), 2.0);
        assert_eq!(py_round(3.5, 0), 4.0);
        assert_eq!(py_round(0.1234565, 6), 0.123456);
    }
}
