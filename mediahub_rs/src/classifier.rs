use crate::model::{Category, MediaItem, MediaKind};
use std::collections::HashMap;
use std::fs;
use std::path::Path;

const SOFTWARE_EXT: &[&str] = &[
    "exe", "dll", "sys", "msi", "bat", "cmd", "ps1", "py", "pyw", "js", "ts",
    "jsx", "tsx", "cs", "cpp", "c", "h", "hpp", "java", "jar", "apk", "so",
    "dylib", "sln", "csproj", "vcxproj", "unity", "uasset", "godot", "tscn",
    "wasm", "pyd", "whl", "rs", "toml",
];

const LITERARY_STRONG_EXT: &[&str] = &[
    "epub", "mobi", "azw3", "fb2", "cbz", "cbr", "docx", "odt", "rtf", "scriv",
];

const LITERARY_TEXT_EXT: &[&str] = &["txt", "md", "pdf", "tex"];

const SOFT_DOCS: &[&str] = &[
    "readme", "license", "licence", "changelog", "changes", "history",
    "requirements", "notice", "copying", "authors", "contributors",
    "contributing", "todo", "install", "manifest", "package", "tsconfig",
    "pyproject", "setup", "cmakelists",
];

const JUNK_SEGMENTS: &[&str] = &[
    "assets", "asset", "sprites", "sprite", "icons", "icon", "icones",
    "textures", "texture", "tilesets", "tiles", "resources", "ressources",
    "node_modules", "steamapps", ".minecraft", "mods", "skins", "packs",
    "emoji", "emotes", "fonts", "polices", "cache", "thumbnails", "vignettes",
    "gui", "ui", "hud", "www", "img", "imgs", "graphics", "graphismes",
    "materials", "shaders", "themes", "templates", "sdk", "samples",
    "examples", "docs", "help", "manual", "characters", "faces", "battlers",
    "animations", "parallaxes", "resourcepacks", "texturepacks", "atlas",
    "spritesheets", "tilemaps", "unity", "unreal", "godot", "bin", "obj",
    "debug", "release", "program files", "program files (x86)", "appdata",
    "application data",
];

const LITERARY_SEGMENTS: &[&str] = &[
    "roman", "romans", "livre", "livres", "bouquin", "bouquins", "chapitre",
    "chapitres", "tome", "tomes", "manuscrit", "manuscrits", "recit", "récit",
    "recits", "récits", "histoire", "histoires", "nouvelle", "nouvelles",
    "fiction", "fictions", "saga", "sagas", "bibliotheque", "bibliothèque",
    "litterature", "littérature", "ecriture", "écriture", "ebook", "ebooks",
    "bd", "manga", "mangas", "comics", "couverture", "couvertures",
    "illustration", "illustrations", "oeuvre", "œuvre", "poesie", "poésie",
    "essai", "essais", "scenario", "scénario", "planches",
];

#[derive(Debug, Clone, Copy, Default)]
pub struct FolderCtx {
    pub has_sw: bool,
    pub has_lit: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum DirRole {
    Software,
    Literary,
    Neutral,
}

pub fn inspect_folder_names(filenames: &[String]) -> FolderCtx {
    let mut ctx = FolderCtx::default();
    for name in filenames {
        let low = name.to_lowercase();
        if matches!(
            low.as_str(),
            "package.json"
                | "pyproject.toml"
                | "cargo.toml"
                | "go.mod"
                | "cmakelists.txt"
                | "makefile"
        ) {
            ctx.has_sw = true;
        }
        let p = Path::new(&low);
        let ext = p.extension().and_then(|e| e.to_str()).unwrap_or("");
        let stem = p.file_stem().and_then(|s| s.to_str()).unwrap_or("");
        if SOFTWARE_EXT.contains(&ext) {
            ctx.has_sw = true;
        } else if LITERARY_STRONG_EXT.contains(&ext) {
            ctx.has_lit = true;
        } else if LITERARY_TEXT_EXT.contains(&ext)
            && !SOFT_DOCS.iter().any(|d| stem.starts_with(d))
        {
            ctx.has_lit = true;
        }
        if ctx.has_sw && ctx.has_lit {
            break;
        }
    }
    ctx
}

fn inspect_folder_disk(dir: &str) -> FolderCtx {
    let mut names = Vec::new();
    if let Ok(rd) = fs::read_dir(dir) {
        for entry in rd.flatten() {
            if let Some(n) = entry.file_name().to_str() {
                names.push(n.to_string());
            }
        }
    }
    inspect_folder_names(&names)
}

fn path_has_segment(path: &str, segments: &[&str]) -> bool {
    let low = path.to_lowercase();
    low.split(['\\', '/'])
        .filter(|s| !s.is_empty())
        .any(|seg| segments.contains(&seg))
}

fn is_screenshot_name(name: &str, dir: &str) -> bool {
    let combined = format!("{}\\{}", dir, name).to_lowercase();
    combined.contains("screenshot")
        || combined.contains("capture")
        || combined.contains("screen_shot")
        || combined.contains("screen shot")
        || combined.contains("imprim")
        || combined.contains("ecran")
        || combined.contains("écran")
}

fn is_photo_name(name: &str) -> bool {
    let up = name.to_uppercase();
    [
        "IMG_", "IMG-", "DSC_", "DSC-", "DSCN", "DSCF", "PXL_", "MVIMG_",
        "PANO_", "PHOTO_", "PIC_", "WP_", "201", "202",
    ]
    .iter()
    .any(|pfx| up.starts_with(pfx))
}

pub fn classify_items(items: &mut [MediaItem], folder_ctx: Option<&HashMap<String, FolderCtx>>) {
    let mut stats: HashMap<String, (usize, usize)> = HashMap::new();
    let mut dirs_orig: HashMap<String, String> = HashMap::new();

    for it in items.iter() {
        let dn = it.dir.to_lowercase();
        dirs_orig.entry(dn.clone()).or_insert_with(|| it.dir.clone());
        let e = stats.entry(dn).or_insert((0, 0));
        if it.kind == MediaKind::Image {
            e.0 += 1;
            if it.size < 150 * 1024 {
                e.1 += 1;
            }
        }
    }

    let mut roles: HashMap<String, DirRole> = HashMap::new();
    for (dn, orig) in &dirs_orig {
        let ctx = folder_ctx
            .and_then(|m| m.get(dn).copied())
            .unwrap_or_else(|| inspect_folder_disk(orig));
        let is_prog_path = path_has_segment(orig, JUNK_SEGMENTS);
        let is_lit_path = path_has_segment(orig, LITERARY_SEGMENTS);
        let (tot, small) = stats.get(dn).copied().unwrap_or((0, 0));
        let is_asset_pack = tot >= 35 && (small as f64 / tot.max(1) as f64) >= 0.85;

        let role = if is_prog_path || (ctx.has_sw && !(is_lit_path && ctx.has_lit)) {
            DirRole::Software
        } else if ctx.has_lit || is_lit_path {
            DirRole::Literary
        } else if is_asset_pack {
            DirRole::Software
        } else {
            DirRole::Neutral
        };
        roles.insert(dn.clone(), role);
    }

    // Propagate parent literary/software roles downward to subfolders
    let mut ordered: Vec<String> = dirs_orig.keys().cloned().collect();
    ordered.sort_by_key(|s| s.len());
    let mut lit_roots: HashMap<String, String> = HashMap::new();

    for dn in &ordered {
        let cur_role = roles.get(dn).copied().unwrap_or(DirRole::Neutral);
        let mut parent_lit: Option<String> = None;
        let mut parent_sw = false;
        let mut cur = Path::new(dn);
        while let Some(par) = cur.parent() {
            let ps = par.to_string_lossy().to_string();
            if ps.is_empty() || ps == cur.to_string_lossy() {
                break;
            }
            match roles.get(&ps).copied() {
                Some(DirRole::Literary) => {
                    parent_lit = Some(
                        lit_roots
                            .get(&ps)
                            .cloned()
                            .or_else(|| dirs_orig.get(&ps).cloned())
                            .unwrap_or(ps),
                    );
                }
                Some(DirRole::Software) => {
                    parent_sw = true;
                    break;
                }
                _ => {}
            }
            cur = par;
        }

        match cur_role {
            DirRole::Literary => {
                let root = parent_lit.unwrap_or_else(|| dirs_orig[dn].clone());
                lit_roots.insert(dn.clone(), root);
            }
            DirRole::Software => {}
            DirRole::Neutral => {
                if parent_sw {
                    roles.insert(dn.clone(), DirRole::Software);
                } else if let Some(root) = parent_lit {
                    roles.insert(dn.clone(), DirRole::Literary);
                    lit_roots.insert(dn.clone(), root);
                }
            }
        }
    }

    for it in items.iter_mut() {
        let dn = it.dir.to_lowercase();
        match roles.get(&dn).copied().unwrap_or(DirRole::Neutral) {
            DirRole::Software => {
                it.cat = Category::Software;
                it.unit = None;
            }
            DirRole::Literary => {
                it.cat = Category::Literary;
                it.unit = Some(lit_roots.get(&dn).cloned().unwrap_or_else(|| it.dir.clone()));
            }
            DirRole::Neutral => {
                it.unit = None;
                if it.kind == MediaKind::Video {
                    it.cat = Category::Video;
                } else if is_screenshot_name(&it.name, &it.dir) {
                    it.cat = Category::Misc;
                } else if is_photo_name(&it.name) || it.size >= 180 * 1024 {
                    it.cat = Category::Photo;
                } else {
                    it.cat = Category::Misc;
                }
            }
        }
    }
}
