use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum MediaKind {
    Image,
    Video,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Category {
    Photo,
    Video,
    Literary,
    Misc,
    Software,
}

impl Category {
    pub const ALL: [Category; 5] = [
        Category::Photo,
        Category::Video,
        Category::Literary,
        Category::Misc,
        Category::Software,
    ];

    pub fn label(self) -> &'static str {
        match self {
            Category::Photo => "Photos personnelles",
            Category::Video => "Vidéos",
            Category::Literary => "Littéraire / Romans",
            Category::Misc => "Divers / Captures",
            Category::Software => "Logiciels & Jeux (Protégé)",
        }
    }

    pub fn short_tag(self) -> &'static str {
        match self {
            Category::Photo => "Photo",
            Category::Video => "Vidéo",
            Category::Literary => "Littéraire",
            Category::Misc => "Divers",
            Category::Software => "Logiciel",
        }
    }

    pub fn folder_name(self) -> &'static str {
        match self {
            Category::Photo => "Photos personnelles",
            Category::Video => "Vidéos",
            Category::Literary => "Littéraire - Romans",
            Category::Misc => "Divers - Captures",
            Category::Software => "Logiciels",
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MediaItem {
    pub path: String,
    pub name: String,
    pub kind: MediaKind,
    pub ext: String,
    pub size: u64,
    pub mtime: i64,
    pub dir: String,
    pub cat: Category,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unit: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AppConfig {
    pub folders: Vec<String>,
    pub dest: String,
    pub include_programs: bool,
    pub hide_software: bool,
    pub min_image_kb: u64,
    pub hide_copies: bool,
    pub show_folder: bool,
    pub excluded: Vec<String>,
    #[serde(default)]
    pub org_declined: bool,
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            folders: default_scan_folders(),
            dest: String::new(),
            include_programs: false,
            hide_software: false,
            min_image_kb: 0,
            hide_copies: false,
            show_folder: true,
            excluded: Vec::new(),
            org_declined: false,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct IndexData {
    pub updated_at: i64,
    pub items: Vec<MediaItem>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MoveBatch {
    pub timestamp: i64,
    pub pairs: Vec<(String, String)>,
}

pub fn data_dir() -> PathBuf {
    let base = if cfg!(target_os = "windows") {
        std::env::var_os("APPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from("."))
    } else if cfg!(target_os = "macos") {
        std::env::var_os("HOME")
            .map(|h| PathBuf::from(h).join("Library").join("Application Support"))
            .unwrap_or_else(|| PathBuf::from("."))
    } else {
        std::env::var_os("XDG_DATA_HOME")
            .map(PathBuf::from)
            .or_else(|| {
                std::env::var_os("HOME")
                    .map(|h| PathBuf::from(h).join(".local").join("share"))
            })
            .unwrap_or_else(|| PathBuf::from("."))
    };
    let dir = base.join("MediaHub");
    let _ = fs::create_dir_all(&dir);
    dir
}

pub fn config_path() -> PathBuf {
    data_dir().join("config.json")
}

pub fn index_path() -> PathBuf {
    data_dir().join("index_rs.json")
}

pub fn favs_path() -> PathBuf {
    data_dir().join("favoris.json")
}

pub fn moves_path() -> PathBuf {
    data_dir().join("moves_history.json")
}

pub fn load_json<T: for<'de> Deserialize<'de> + Default>(path: &Path) -> T {
    fs::read_to_string(path)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

pub fn save_json<T: Serialize>(path: &Path, val: &T) {
    if let Ok(s) = serde_json::to_string(val) {
        let tmp = path.with_extension("tmp");
        if fs::write(&tmp, s).is_ok() {
            let _ = fs::rename(&tmp, path);
        }
    }
}

pub fn load_favs() -> HashSet<String> {
    let list: Vec<String> = load_json(&favs_path());
    list.into_iter().collect()
}

pub fn save_favs(favs: &HashSet<String>) {
    let mut list: Vec<&String> = favs.iter().collect();
    list.sort();
    save_json(&favs_path(), &list);
}

pub fn all_drives() -> Vec<String> {
    let mut out = Vec::new();
    if cfg!(target_os = "windows") {
        for b in b'C'..=b'Z' {
            let drive = format!("{}:\\", b as char);
            if Path::new(&drive).exists() {
                out.push(drive);
            }
        }
        if out.is_empty() {
            out.push("C:\\".to_string());
        }
    } else if cfg!(target_os = "macos") {
        if let Some(home) = std::env::var_os("HOME") {
            out.push(PathBuf::from(home).to_string_lossy().into_owned());
        }
        if let Ok(rd) = fs::read_dir("/Volumes") {
            for entry in rd.flatten() {
                let p = entry.path();
                if p.is_dir() {
                    out.push(p.to_string_lossy().into_owned());
                }
            }
        }
        if out.is_empty() {
            out.push("/".to_string());
        }
    } else {
        if let Some(home) = std::env::var_os("HOME") {
            out.push(PathBuf::from(home).to_string_lossy().into_owned());
        }
        for mount_root in ["/mnt", "/media", "/run/media"] {
            if let Ok(rd) = fs::read_dir(mount_root) {
                for entry in rd.flatten() {
                    let p = entry.path();
                    if p.is_dir() {
                        out.push(p.to_string_lossy().into_owned());
                    }
                }
            }
        }
        if out.is_empty() {
            out.push("/".to_string());
        }
    }
    out
}

pub fn default_scan_folders() -> Vec<String> {
    let mut out = Vec::new();
    let home = if cfg!(target_os = "windows") {
        std::env::var_os("USERPROFILE").map(PathBuf::from)
    } else {
        std::env::var_os("HOME").map(PathBuf::from)
    };
    if let Some(profile) = home {
        for sub in ["Pictures", "Images", "Videos", "Movies", "Documents", "Desktop", "Downloads"] {
            let p = profile.join(sub);
            if p.is_dir() {
                out.push(p.to_string_lossy().into_owned());
            }
        }
    }
    if out.is_empty() {
        return all_drives();
    }
    out
}

pub fn human_size(bytes: u64) -> String {
    let mut v = bytes as f64;
    for unit in ["o", "Ko", "Mo", "Go", "To"] {
        if v < 1024.0 || unit == "To" {
            return if unit == "o" {
                format!("{:.0} {}", v, unit)
            } else {
                format!("{:.1} {}", v, unit)
            };
        }
        v /= 1024.0;
    }
    format!("{} o", bytes)
}
