use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::mpsc;
use walkdir::WalkDir;

#[derive(Debug, Clone)]
pub enum MoveOp {
    File { src: String, dest_dir: String },
    Dir { src_dir: String, dest_parent: String },
}

pub enum OpMsg {
    Progress { done: usize, total: usize, label: String },
    Done { moved_pairs: Vec<(String, String)>, errors: Vec<String>, is_move: bool },
}

pub fn unique_dest(dest_dir: &Path, name: &str) -> PathBuf {
    let candidate = dest_dir.join(name);
    if !candidate.exists() {
        return candidate;
    }
    let p = Path::new(name);
    let stem = p.file_stem().and_then(|s| s.to_str()).unwrap_or(name);
    let ext = p.extension().and_then(|e| e.to_str());
    let mut n = 2usize;
    loop {
        let next_name = match ext {
            Some(e) if !e.is_empty() => format!("{} ({}).{}", stem, n, e),
            _ => format!("{} ({})", stem, n),
        };
        let c = dest_dir.join(next_name);
        if !c.exists() {
            return c;
        }
        n += 1;
    }
}

fn verified_move_file(src: &Path, dst: &Path) -> Result<bool, String> {
    let abs_src = fs::canonicalize(src).unwrap_or_else(|_| src.to_path_buf());
    if let Ok(abs_dst) = fs::canonicalize(dst) {
        if abs_src == abs_dst {
            return Ok(false);
        }
    }
    if let Some(par) = dst.parent() {
        fs::create_dir_all(par).map_err(|e| e.to_string())?;
    }
    let src_size = fs::metadata(src).map_err(|e| e.to_string())?.len();
    fs::copy(src, dst).map_err(|e| e.to_string())?;
    let dst_size = fs::metadata(dst).map_err(|e| e.to_string())?.len();
    if dst_size != src_size {
        let _ = fs::remove_file(dst);
        return Err("Vérification de taille échouée après copie".to_string());
    }
    fs::remove_file(src).map_err(|e| e.to_string())?;
    Ok(true)
}

pub fn start_move_ops(ops: Vec<MoveOp>) -> mpsc::Receiver<OpMsg> {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut moved_pairs = Vec::new();
        let mut errors = Vec::new();
        let total = ops.len();

        for (idx, op) in ops.into_iter().enumerate() {
            match op {
                MoveOp::File { src, dest_dir } => {
                    let src_p = Path::new(&src);
                    let name = src_p
                        .file_name()
                        .and_then(|n| n.to_str())
                        .unwrap_or("fichier")
                        .to_string();
                    let _ = tx.send(OpMsg::Progress {
                        done: idx + 1,
                        total,
                        label: name.clone(),
                    });
                    if !src_p.is_file() {
                        continue;
                    }
                    let dst_dir = Path::new(&dest_dir);
                    if let Err(e) = fs::create_dir_all(dst_dir) {
                        errors.push(format!("{} : {}", name, e));
                        continue;
                    }
                    let cible = unique_dest(dst_dir, &name);
                    match verified_move_file(src_p, &cible) {
                        Ok(true) => {
                            moved_pairs.push((src, cible.to_string_lossy().into_owned()));
                        }
                        Ok(false) => {}
                        Err(e) => errors.push(format!("{} : {}", name, e)),
                    }
                }
                MoveOp::Dir { src_dir, dest_parent } => {
                    let src_p = Path::new(&src_dir);
                    let folder_name = src_p
                        .file_name()
                        .and_then(|n| n.to_str())
                        .unwrap_or("Dossier")
                        .to_string();
                    let _ = tx.send(OpMsg::Progress {
                        done: idx + 1,
                        total,
                        label: folder_name.clone(),
                    });
                    if !src_p.is_dir() {
                        continue;
                    }
                    let dst_parent_p = Path::new(&dest_parent);
                    let norm_src = src_dir.to_lowercase();
                    let norm_dst = dest_parent.to_lowercase();
                    let sep = std::path::MAIN_SEPARATOR;
                    if norm_dst == norm_src || norm_dst.starts_with(&format!("{}{}", norm_src, sep)) {
                        errors.push(format!(
                            "{} : impossible de déplacer un dossier dans lui-même",
                            folder_name
                        ));
                        continue;
                    }
                    if let Err(e) = fs::create_dir_all(dst_parent_p) {
                        errors.push(format!("{} : {}", folder_name, e));
                        continue;
                    }
                    let target_root = unique_dest(dst_parent_p, &folder_name);
                    let mut dir_failed = false;
                    for entry in WalkDir::new(src_p).into_iter().flatten() {
                        if !entry.file_type().is_file() {
                            continue;
                        }
                        let fsrc = entry.path();
                        let rel = match fsrc.strip_prefix(src_p) {
                            Ok(r) => r,
                            Err(_) => continue,
                        };
                        let fdst = target_root.join(rel);
                        match verified_move_file(fsrc, &fdst) {
                            Ok(true) => {
                                moved_pairs.push((
                                    fsrc.to_string_lossy().into_owned(),
                                    fdst.to_string_lossy().into_owned(),
                                ));
                            }
                            Ok(false) => {}
                            Err(e) => {
                                errors.push(format!(
                                    "{} : {}",
                                    fsrc.file_name().and_then(|n| n.to_str()).unwrap_or("?"),
                                    e
                                ));
                                dir_failed = true;
                            }
                        }
                    }
                    if !dir_failed {
                        let _ = fs::remove_dir_all(src_p);
                    }
                }
            }
        }
        let _ = tx.send(OpMsg::Done {
            moved_pairs,
            errors,
            is_move: true,
        });
    });
    rx
}

pub fn start_copy_ops(ops: Vec<MoveOp>) -> mpsc::Receiver<OpMsg> {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut copied = Vec::new();
        let mut errors = Vec::new();
        let total = ops.len();

        for (idx, op) in ops.into_iter().enumerate() {
            match op {
                MoveOp::File { src, dest_dir } => {
                    let src_p = Path::new(&src);
                    let name = src_p
                        .file_name()
                        .and_then(|n| n.to_str())
                        .unwrap_or("fichier")
                        .to_string();
                    let _ = tx.send(OpMsg::Progress {
                        done: idx + 1,
                        total,
                        label: name.clone(),
                    });
                    let dst_dir = Path::new(&dest_dir);
                    if let Err(e) = fs::create_dir_all(dst_dir) {
                        errors.push(format!("{} : {}", name, e));
                        continue;
                    }
                    let cible = unique_dest(dst_dir, &name);
                    match fs::copy(src_p, &cible) {
                        Ok(_) => copied.push((src, cible.to_string_lossy().into_owned())),
                        Err(e) => errors.push(format!("{} : {}", name, e)),
                    }
                }
                MoveOp::Dir { src_dir, dest_parent } => {
                    let src_p = Path::new(&src_dir);
                    let folder_name = src_p
                        .file_name()
                        .and_then(|n| n.to_str())
                        .unwrap_or("Dossier")
                        .to_string();
                    let _ = tx.send(OpMsg::Progress {
                        done: idx + 1,
                        total,
                        label: folder_name.clone(),
                    });
                    let dst_parent_p = Path::new(&dest_parent);
                    if let Err(e) = fs::create_dir_all(dst_parent_p) {
                        errors.push(format!("{} : {}", folder_name, e));
                        continue;
                    }
                    let target_root = unique_dest(dst_parent_p, &folder_name);
                    for entry in WalkDir::new(src_p).into_iter().flatten() {
                        if !entry.file_type().is_file() {
                            continue;
                        }
                        let fsrc = entry.path();
                        let rel = match fsrc.strip_prefix(src_p) {
                            Ok(r) => r,
                            Err(_) => continue,
                        };
                        let fdst = target_root.join(rel);
                        if let Some(par) = fdst.parent() {
                            let _ = fs::create_dir_all(par);
                        }
                        match fs::copy(fsrc, &fdst) {
                            Ok(_) => copied.push((
                                fsrc.to_string_lossy().into_owned(),
                                fdst.to_string_lossy().into_owned(),
                            )),
                            Err(e) => errors.push(format!("{} : {}", folder_name, e)),
                        }
                    }
                }
            }
        }
        let _ = tx.send(OpMsg::Done {
            moved_pairs: copied,
            errors,
            is_move: false,
        });
    });
    rx
}

pub fn open_external(path: &str) {
    #[cfg(target_os = "windows")]
    let _ = Command::new("cmd").args(["/C", "start", "", path]).spawn();

    #[cfg(target_os = "macos")]
    let _ = Command::new("open").arg(path).spawn();

    #[cfg(all(unix, not(target_os = "macos")))]
    let _ = Command::new("xdg-open").arg(path).spawn();
}

pub fn reveal_in_explorer(path: &str) {
    #[cfg(target_os = "windows")]
    let _ = Command::new("explorer")
        .arg(format!("/select,{}", path))
        .spawn();

    #[cfg(target_os = "macos")]
    let _ = Command::new("open").args(["-R", path]).spawn();

    #[cfg(all(unix, not(target_os = "macos")))]
    if let Some(parent) = Path::new(path).parent() {
        let _ = Command::new("xdg-open").arg(parent).spawn();
    }
}
