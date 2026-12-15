fn main() {
    println!("cargo:rerun-if-changed=assets/pukey.ico");
    winresource::WindowsResource::new()
        .set_icon("assets/pukey.ico")
        .set("ProductName", "PUKEY Desk")
        .set("FileDescription", "PUKEY Desk")
        .compile()
        .unwrap();
}
