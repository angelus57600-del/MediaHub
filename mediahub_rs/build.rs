fn main() {
    if std::env::var_os("CARGO_CFG_WINDOWS").is_some() {
        let mut res = winresource::WindowsResource::new();
        let ico = std::path::Path::new("../MediaHub.ico");
        if ico.exists() {
            res.set_icon("../MediaHub.ico");
        }
        let _ = res.compile();
    }
}
