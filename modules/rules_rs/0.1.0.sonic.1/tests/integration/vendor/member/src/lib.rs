cfg_if::cfg_if! {
    if #[cfg(unix)] {
        pub fn platform() -> &'static str { "unix" }
    } else {
        pub fn platform() -> &'static str { "other" }
    }
}
