use crate::classifier::{classify_items, inspect_folder_names, FolderCtx};
use crate::model::{Category, MediaItem, MediaKind};
use std::collections::{HashMap, HashSet};
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::time::{Instant, UNIX_EPOCH};
use walkdir::WalkDir;

const IMAGE_EXT: &[&str] = &[
    "jpg", "jpeg", "jpe", "jfif", "png", "gif", "bmp", "webp", "tif", "tiff",
    "ico", "avif", "heic", "heif", "svg", "raw", "cr2", "nef", "arw", "dng",
];

const VIDEO_EXT: &[&str] = &[
    "mp4", "m4v", "mkv", "avi", "mov", "wmv", "flv", "webm", "mpg", "mpeg",
    "3gp", "ts", "m2ts", "mts", "ogv", "divx", "vob", "rmvb", "asf",
];

const SKIP_DIRS: &[&str] = &[
    "$recycle.bin", "system volume information", "windows", "winsxs",
    "node_modules", ".git", ".svn", "__pycache__", "programdata",
    "$windows.~bt", "$windows.~ws", "recovery", "perflogs", "msocache",
    "packages", "inetcache", "webcache", "temporary internet files",
    ".cache", "cache", "cache2", "code cache", "gpucache", "shadercache",
    "service worker", "temp", "tmp", "microsoft", "nvidia corporation",
    "intel", "amd", "target", ".trash", ".trashes", "proc", "sys", "dev",
    "run", "snap", "lost+found",
];

const PROGRAM_DIRS: &[&str] = &[
    "program files", "program files (x86)", "appdata",
    "application data", "local settings", "applications", "library",
    "system", "usr", "var", "opt", "bin", "sbin", "lib", "lib64",
];

const MIN_SIZE: u64 = 15 * 1024;

pub enum ScanMsg {
    Progress { dir: String, count: usize },
    Done { items: Vec<MediaItem> },
}

fn should_skip_dir(name: &str, include_programs: bool) -> bool {
    let low = name.to_lowercase();
    if SKIP_DIRS.contains(&low.as_str()) {
        return true;
    }
    if !include_programs && PROGRAM_DIRS.contains(&low.as_str()) {
        return true;
    }
    false
}

pub fn start_scan(
    folders: Vec<String>,
    include_programs: bool,
    stop: Arc<AtomicBool>,
) -> mpsc::Receiver<ScanMsg> {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut items: Vec<MediaItem> = Vec::new();
        let mut seen: HashSet<String> = HashSet::new();
        let mut folder_files: HashMap<String, Vec<String>> = HashMap::new();
        let mut last_emit = Instant::now();

        for root_dir in &folders {
            if stop.load(Ordering::Relaxed) {
                break;
            }
            if !Path::new(root_dir).is_dir() {
                continue;
            }
            let walker = WalkDir::new(root_dir).into_iter().filter_entry(|e| {
                if e.depth() > 0 && e.file_type().is_dir() {
                    if let Some(name) = e.file_name().to_str() {
                        return !should_skip_dir(name, include_programs);
                    }
                }
                true
            });

            for entry in walker.flatten() {
                if stop.load(Ordering::Relaxed) {
                    break;
                }
                if !entry.file_type().is_file() {
                    continue;
                }
                let path = entry.path();
                let parent = match path.parent() {
                    Some(p) => p,
                    None => continue,
                };
                let dir_str = parent.to_string_lossy().into_owned();
                let dir_low = dir_str.to_lowercase();
                let fname = entry.file_name().to_string_lossy().into_owned();

                folder_files
                    .entry(dir_low.clone())
                    .or_default()
                    .push(fname.clone());

                let ext = path
                    .extension()
                    .and_then(|e| e.to_str())
                    .map(|e| e.to_lowercase())
                    .unwrap_or_default();

                let kind = if IMAGE_EXT.contains(&ext.as_str()) {
                    MediaKind::Image
                } else if VIDEO_EXT.contains(&ext.as_str()) {
                    MediaKind::Video
                } else {
                    continue;
                };

                let full = path.to_string_lossy().into_owned();
                let key = full.to_lowercase();
                if !seen.insert(key) {
                    continue;
                }

                let meta = match entry.metadata() {
                    Ok(m) => m,
                    Err(_) => continue,
                };
                let size = meta.len();
                if size < MIN_SIZE {
                    continue;
                }
                let mtime = meta
                    .modified()
                    .ok()
                    .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
                    .map(|d| d.as_secs() as i64)
                    .unwrap_or(0);

                items.push(MediaItem {
                    path: full,
                    name: fname,
                    kind,
                    ext: format!(".{}", ext),
                    size,
                    mtime,
                    dir: dir_str.clone(),
                    cat: Category::Misc,
                    unit: None,
                });

                if last_emit.elapsed().as_millis() > 150 {
                    last_emit = Instant::now();
                    let _ = tx.send(ScanMsg::Progress {
                        dir: dir_str,
                        count: items.len(),
                    });
                }
            }
        }

        let ctx_map: HashMap<String, FolderCtx> = folder_files
            .into_iter()
            .map(|(k, v)| (k, inspect_folder_names(&v)))
            .collect();

        classify_items(&mut items, Some(&ctx_map));
        items.sort_by(|a, b| b.mtime.cmp(&a.mtime));
        let _ = tx.send(ScanMsg::Done { items });
    });
    rx
}
