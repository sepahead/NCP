fn main() {
    // A statically linked Python must not load a second interpreter via libpython.
    println!("cargo:rerun-if-env-changed=PYO3_BUILD_EXTENSION_MODULE");
    println!("cargo:rustc-check-cfg=cfg(extension_module)");
    if std::env::var("PYO3_BUILD_EXTENSION_MODULE").as_deref() == Ok("1") {
        println!("cargo:rustc-cfg=extension_module");
        pyo3_build_config::add_extension_module_link_args();
    }
}
