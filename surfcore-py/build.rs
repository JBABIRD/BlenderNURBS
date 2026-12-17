// SPDX-License-Identifier: Apache-2.0
//! On macOS a Python extension leaves Python's own symbols open: they come from the program that loads it (Blender).
fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("macos") {
        println!("cargo:rustc-cdylib-link-arg=-undefined");
        println!("cargo:rustc-cdylib-link-arg=dynamic_lookup");
        println!("cargo:rustc-cdylib-link-arg=-Wl,-install_name,@rpath/surfcore_py.abi3.so");
    }
}
