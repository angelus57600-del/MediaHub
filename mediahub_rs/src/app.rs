use crate::classifier::classify_items;
use crate::model::{
    all_drives, config_path, human_size, index_path, load_favs, load_json, moves_path,
    save_favs, save_json, AppConfig, Category, IndexData, MediaItem, MediaKind, MoveBatch,
};
use crate::ops::{open_external, reveal_in_explorer, start_copy_ops, start_move_ops, MoveOp, OpMsg};
use crate::scanner::{start_scan, ScanMsg};
use eframe::egui;
use std::collections::{HashMap, HashSet};
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::time::{Instant, SystemTime, UNIX_EPOCH};

const LOGO_BYTES: &[u8] = include_bytes!("../../logo.png");

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum TypeFilter {
    All,
    Images,
    Videos,
    Literary,
    Software,
    Favorites,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum SortMode {
    Newest,
    Oldest,
    NameAsc,
    Largest,
    Smallest,
}

impl SortMode {
    fn label(self) -> &'static str {
        match self {
            SortMode::Newest => "Plus récents",
            SortMode::Oldest => "Plus anciens",
            SortMode::NameAsc => "Nom (A-Z)",
            SortMode::Largest => "Plus gros",
            SortMode::Smallest => "Plus petits",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum NavMode {
    Folders,
    Categories,
    Years,
}

impl NavMode {
    fn label(self) -> &'static str {
        match self {
            NavMode::Folders => "Par dossiers",
            NavMode::Categories => "Par catégories",
            NavMode::Years => "Par années",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
enum NavFilter {
    None,
    Folder(String),
    Category(Category),
    Year(i32),
}

struct ThumbResult {
    path: String,
    rgba: Vec<u8>,
    w: usize,
    h: usize,
}

struct OrgModalState {
    selected_cats: HashSet<Category>,
    mode: usize, // 0: visualiser, 1: copier, 2: deplacer
    dest: String,
}

struct LitMovePrompt {
    items: Vec<MediaItem>,
    dest: String,
    units: Vec<String>,
}

pub struct MediaHubApp {
    cfg: AppConfig,
    items: Vec<MediaItem>,
    filtered_indices: Vec<usize>,
    favs: HashSet<String>,
    selected: HashSet<String>,
    last_clicked: Option<usize>,

    // Filters & sorting
    search: String,
    type_filter: TypeFilter,
    sort_mode: SortMode,
    nav_mode: NavMode,
    nav_filter: NavFilter,
    thumb_size: f32,

    // Startup splash
    splash_start: Instant,
    splash_done: bool,
    logo_tex: Option<egui::TextureHandle>,

    // Async scan & file ops
    scan_rx: Option<mpsc::Receiver<ScanMsg>>,
    scan_stop: Arc<AtomicBool>,
    scan_status: String,
    op_rx: Option<mpsc::Receiver<OpMsg>>,
    op_progress: Option<(usize, usize, String)>,

    // Thumbnails
    thumb_tx: mpsc::Sender<String>,
    thumb_rx: mpsc::Receiver<Option<ThumbResult>>,
    thumbs: HashMap<String, egui::TextureHandle>,
    pending_thumbs: HashSet<String>,
    failed_thumbs: HashSet<String>,

    // Modals & status
    status_msg: String,
    notice_msg: Option<String>,
    show_folders_dlg: bool,
    show_filters_dlg: bool,
    show_about_dlg: bool,
    org_modal: Option<OrgModalState>,
    lit_prompt: Option<LitMovePrompt>,
    viewer_idx: Option<usize>,
    viewer_tex: Option<(String, egui::TextureHandle)>,
}

impl MediaHubApp {
    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        apply_sober_theme(&cc.egui_ctx);

        let logo_tex = image::load_from_memory(LOGO_BYTES).ok().map(|img| {
            let rgba = img.into_rgba8();
            let size = [rgba.width() as usize, rgba.height() as usize];
            let color = egui::ColorImage::from_rgba_unmultiplied(size, rgba.as_raw());
            cc.egui_ctx
                .load_texture("mediahub_logo", color, egui::TextureOptions::LINEAR)
        });

        let cfg: AppConfig = load_json(&config_path());
        let mut idx_data: IndexData = load_json(&index_path());
        if !idx_data.items.is_empty() {
            classify_items(&mut idx_data.items, None);
        }
        let favs = load_favs();

        // Background thumbnail decoder pool (4 workers)
        let (req_tx, req_rx) = mpsc::channel::<String>();
        let (res_tx, res_rx) = mpsc::channel::<Option<ThumbResult>>();
        let req_rx = Arc::new(std::sync::Mutex::new(req_rx));
        for _ in 0..4 {
            let rx = Arc::clone(&req_rx);
            let tx = res_tx.clone();
            std::thread::spawn(move || loop {
                let path = {
                    let guard = match rx.lock() {
                        Ok(g) => g,
                        Err(_) => break,
                    };
                    match guard.recv() {
                        Ok(p) => p,
                        Err(_) => break,
                    }
                };
                let res = decode_thumb(&path, 200);
                let _ = tx.send(res);
            });
        }

        let status_msg = if idx_data.items.is_empty() {
            "Prêt.".to_string()
        } else {
            format!("Index chargé : {} éléments.", idx_data.items.len())
        };

        let mut app = Self {
            cfg,
            items: idx_data.items,
            filtered_indices: Vec::new(),
            favs,
            selected: HashSet::new(),
            last_clicked: None,
            search: String::new(),
            type_filter: TypeFilter::All,
            sort_mode: SortMode::Newest,
            nav_mode: NavMode::Folders,
            nav_filter: NavFilter::None,
            thumb_size: 164.0,
            splash_start: Instant::now(),
            splash_done: false,
            logo_tex,
            scan_rx: None,
            scan_stop: Arc::new(AtomicBool::new(false)),
            scan_status: String::new(),
            op_rx: None,
            op_progress: None,
            thumb_tx: req_tx,
            thumb_rx: res_rx,
            thumbs: HashMap::new(),
            pending_thumbs: HashSet::new(),
            failed_thumbs: HashSet::new(),
            status_msg,
            notice_msg: None,
            show_folders_dlg: false,
            show_filters_dlg: false,
            show_about_dlg: false,
            org_modal: None,
            lit_prompt: None,
            viewer_idx: None,
            viewer_tex: None,
        };
        app.rebuild_filter();
        app
    }

    fn rebuild_filter(&mut self) {
        let term = self.search.trim().to_lowercase();
        let excluded_low: Vec<String> = self.cfg.excluded.iter().map(|s| s.to_lowercase()).collect();
        let min_bytes = self.cfg.min_image_kb * 1024;
        let mut seen_copies: HashSet<(String, u64)> = HashSet::new();

        let mut out: Vec<usize> = self
            .items
            .iter()
            .enumerate()
            .filter(|(_, it)| {
                let d_low = it.dir.to_lowercase();
                if excluded_low.iter().any(|ex| d_low.starts_with(ex)) {
                    return false;
                }
                if self.cfg.hide_software && it.cat == Category::Software {
                    return false;
                }
                if min_bytes > 0 && it.kind == MediaKind::Image && it.size < min_bytes {
                    return false;
                }
                match &self.nav_filter {
                    NavFilter::None => {}
                    NavFilter::Folder(f) => {
                        if !d_low.starts_with(&f.to_lowercase()) {
                            return false;
                        }
                    }
                    NavFilter::Category(c) => {
                        if it.cat != *c {
                            return false;
                        }
                    }
                    NavFilter::Year(y) => {
                        if year_of(it.mtime) != *y {
                            return false;
                        }
                    }
                }
                match self.type_filter {
                    TypeFilter::All => {}
                    TypeFilter::Images => {
                        if it.kind != MediaKind::Image {
                            return false;
                        }
                    }
                    TypeFilter::Videos => {
                        if it.kind != MediaKind::Video {
                            return false;
                        }
                    }
                    TypeFilter::Literary => {
                        if it.cat != Category::Literary {
                            return false;
                        }
                    }
                    TypeFilter::Software => {
                        if it.cat != Category::Software {
                            return false;
                        }
                    }
                    TypeFilter::Favorites => {
                        if !self.favs.contains(&it.path) {
                            return false;
                        }
                    }
                }
                if !term.is_empty() {
                    let hay_n = it.name.to_lowercase();
                    if !term.split_whitespace().all(|w| hay_n.contains(w) || d_low.contains(w)) {
                        return false;
                    }
                }
                if self.cfg.hide_copies {
                    let key = (it.name.to_lowercase(), it.size);
                    if !seen_copies.insert(key) {
                        return false;
                    }
                }
                true
            })
            .map(|(i, _)| i)
            .collect();

        out.sort_by(|&a, &b| {
            let ia = &self.items[a];
            let ib = &self.items[b];
            match self.sort_mode {
                SortMode::Newest => ib.mtime.cmp(&ia.mtime),
                SortMode::Oldest => ia.mtime.cmp(&ib.mtime),
                SortMode::NameAsc => ia.name.to_lowercase().cmp(&ib.name.to_lowercase()),
                SortMode::Largest => ib.size.cmp(&ia.size),
                SortMode::Smallest => ia.size.cmp(&ib.size),
            }
        });

        self.filtered_indices = out;
    }

    fn begin_scan(&mut self) {
        if self.scan_rx.is_some() {
            self.scan_stop.store(true, Ordering::Relaxed);
            self.scan_status = "Arrêt en cours...".to_string();
            return;
        }
        self.scan_stop = Arc::new(AtomicBool::new(false));
        self.scan_rx = Some(start_scan(
            self.cfg.folders.clone(),
            self.cfg.include_programs,
            Arc::clone(&self.scan_stop),
        ));
        self.scan_status = "Analyse en cours...".to_string();
    }

    fn poll_background(&mut self, ctx: &egui::Context) {
        // Scan messages
        if let Some(rx) = &self.scan_rx {
            let mut finished = None;
            while let Ok(msg) = rx.try_recv() {
                match msg {
                    ScanMsg::Progress { dir, count } => {
                        self.scan_status = format!("Analyse : {} fichiers — {}", count, dir);
                    }
                    ScanMsg::Done { items } => {
                        finished = Some(items);
                    }
                }
            }
            if let Some(items) = finished {
                self.scan_rx = None;
                self.scan_status.clear();
                self.items = items;
                let now = epoch_now();
                save_json(
                    &index_path(),
                    &IndexData {
                        updated_at: now,
                        items: self.items.clone(),
                    },
                );
                self.rebuild_filter();
                self.status_msg = format!("Analyse terminée : {} éléments.", self.items.len());
                if !self.items.is_empty() && !self.cfg.org_declined {
                    self.open_org_modal();
                }
            }
            ctx.request_repaint();
        }

        // File ops messages
        if let Some(rx) = &self.op_rx {
            let mut finished = None;
            while let Ok(msg) = rx.try_recv() {
                match msg {
                    OpMsg::Progress { done, total, label } => {
                        self.op_progress = Some((done, total, label));
                    }
                    OpMsg::Done {
                        moved_pairs,
                        errors,
                        is_move,
                    } => {
                        finished = Some((moved_pairs, errors, is_move));
                    }
                }
            }
            if let Some((pairs, errors, is_move)) = finished {
                self.op_rx = None;
                self.op_progress = None;
                if is_move && !pairs.is_empty() {
                    let map: HashMap<String, String> = pairs
                        .iter()
                        .map(|(s, d)| (s.to_lowercase(), d.clone()))
                        .collect();
                    let mut new_favs = HashSet::new();
                    for f in &self.favs {
                        if let Some(nf) = map.get(&f.to_lowercase()) {
                            new_favs.insert(nf.clone());
                        } else {
                            new_favs.insert(f.clone());
                        }
                    }
                    self.favs = new_favs;
                    save_favs(&self.favs);

                    for it in &mut self.items {
                        if let Some(np) = map.get(&it.path.to_lowercase()) {
                            let p = Path::new(np);
                            it.path = np.clone();
                            it.name = p
                                .file_name()
                                .and_then(|n| n.to_str())
                                .unwrap_or(&it.name)
                                .to_string();
                            it.dir = p
                                .parent()
                                .map(|d| d.to_string_lossy().into_owned())
                                .unwrap_or_default();
                        }
                    }
                    classify_items(&mut self.items, None);
                    save_json(
                        &index_path(),
                        &IndexData {
                            updated_at: epoch_now(),
                            items: self.items.clone(),
                        },
                    );
                    let mut hist: Vec<MoveBatch> = load_json(&moves_path());
                    hist.push(MoveBatch {
                        timestamp: epoch_now(),
                        pairs: pairs.clone(),
                    });
                    if hist.len() > 10 {
                        let start = hist.len() - 10;
                        hist = hist[start..].to_vec();
                    }
                    save_json(&moves_path(), &hist);
                    self.selected.clear();
                    self.rebuild_filter();
                }

                let action = if is_move { "déplacé(s)" } else { "copié(s)" };
                let mut msg = format!("{} fichier(s) {}.", pairs.len(), action);
                if !errors.is_empty() {
                    msg.push_str(&format!(
                        "\n\n{} erreur(s) :\n- {}",
                        errors.len(),
                        errors.iter().take(6).cloned().collect::<Vec<_>>().join("\n- ")
                    ));
                }
                self.notice_msg = Some(msg);
            }
            ctx.request_repaint();
        }

        // Thumbnails
        while let Ok(res) = self.thumb_rx.try_recv() {
            if let Some(tr) = res {
                self.pending_thumbs.remove(&tr.path);
                let color = egui::ColorImage::from_rgba_unmultiplied([tr.w, tr.h], &tr.rgba);
                let tex = ctx.load_texture(&tr.path, color, egui::TextureOptions::LINEAR);
                self.thumbs.insert(tr.path, tex);
            }
        }
    }

    fn open_org_modal(&mut self) {
        let mut selected_cats = HashSet::new();
        for cat in [Category::Photo, Category::Video, Category::Literary, Category::Misc] {
            if self.items.iter().any(|i| i.cat == cat) {
                selected_cats.insert(cat);
            }
        }
        self.org_modal = Some(OrgModalState {
            selected_cats,
            mode: 0,
            dest: self.cfg.dest.clone(),
        });
    }

    fn selected_items(&self) -> Vec<MediaItem> {
        self.items
            .iter()
            .filter(|i| self.selected.contains(&i.path))
            .cloned()
            .collect()
    }

    fn trigger_copy(&mut self) {
        let items = self.selected_items();
        if items.is_empty() {
            self.notice_msg = Some("Sélectionnez d'abord des fichiers à copier.".to_string());
            return;
        }
        let dest = if self.cfg.dest.trim().is_empty() {
            match rfd::FileDialog::new().pick_folder() {
                Some(p) => {
                    let s = p.to_string_lossy().into_owned();
                    self.cfg.dest = s.clone();
                    save_json(&config_path(), &self.cfg);
                    s
                }
                None => return,
            }
        } else {
            self.cfg.dest.trim().to_string()
        };
        let ops = items
            .into_iter()
            .map(|i| MoveOp::File {
                src: i.path,
                dest_dir: dest.clone(),
            })
            .collect();
        self.op_rx = Some(start_copy_ops(ops));
    }

    fn trigger_move(&mut self) {
        let items = self.selected_items();
        if items.is_empty() {
            self.notice_msg = Some("Sélectionnez d'abord des fichiers à déplacer.".to_string());
            return;
        }
        let dest = if self.cfg.dest.trim().is_empty() {
            match rfd::FileDialog::new().pick_folder() {
                Some(p) => {
                    let s = p.to_string_lossy().into_owned();
                    self.cfg.dest = s.clone();
                    save_json(&config_path(), &self.cfg);
                    s
                }
                None => return,
            }
        } else {
            self.cfg.dest.trim().to_string()
        };

        let sw_count = items.iter().filter(|i| i.cat == Category::Software).count();
        let movable: Vec<MediaItem> = items
            .into_iter()
            .filter(|i| i.cat != Category::Software)
            .collect();

        if sw_count > 0 {
            self.notice_msg = Some(format!(
                "{} élément(s) appartiennent à un logiciel ou jeu et sont protégés pour ne rien casser.\n\nUtilisez « Copier » si vous souhaitez en faire une copie.",
                sw_count
            ));
            if movable.is_empty() {
                return;
            }
        }

        let lit_units: Vec<String> = {
            let mut set = HashSet::new();
            let mut v = Vec::new();
            for it in &movable {
                if it.cat == Category::Literary {
                    let u = it.unit.clone().unwrap_or_else(|| it.dir.clone());
                    if set.insert(u.to_lowercase()) {
                        v.push(u);
                    }
                }
            }
            v
        };

        if !lit_units.is_empty() {
            self.lit_prompt = Some(LitMovePrompt {
                items: movable,
                dest,
                units: lit_units,
            });
            return;
        }

        let ops = movable
            .into_iter()
            .map(|i| MoveOp::File {
                src: i.path,
                dest_dir: dest.clone(),
            })
            .collect();
        self.op_rx = Some(start_move_ops(ops));
    }

    fn undo_last_move(&mut self) {
        let mut hist: Vec<MoveBatch> = load_json(&moves_path());
        let last = match hist.pop() {
            Some(b) if !b.pairs.is_empty() => b,
            _ => {
                self.notice_msg = Some("Aucun déplacement récent à annuler.".to_string());
                return;
            }
        };
        save_json(&moves_path(), &hist);
        let ops: Vec<MoveOp> = last
            .pairs
            .into_iter()
            .filter(|(_, dst)| Path::new(dst).is_file())
            .filter_map(|(src, dst)| {
                Path::new(&src).parent().map(|par| MoveOp::File {
                    src: dst,
                    dest_dir: par.to_string_lossy().into_owned(),
                })
            })
            .collect();
        if !ops.is_empty() {
            self.op_rx = Some(start_move_ops(ops));
        }
    }

    fn render_splash(&mut self, ctx: &egui::Context) {
        let elapsed = self.splash_start.elapsed().as_secs_f32();
        if elapsed >= 0.85 {
            self.splash_done = true;
            return;
        }
        ctx.request_repaint();

        egui::CentralPanel::default()
            .frame(egui::Frame::none().fill(egui::Color32::from_rgb(24, 25, 27)))
            .show(ctx, |ui| {
                ui.centered_and_justified(|ui| {
                    ui.vertical_centered(|ui| {
                        ui.add_space(ui.available_height() * 0.30);
                        if let Some(tex) = &self.logo_tex {
                            ui.image((tex.id(), egui::vec2(88.0, 88.0)));
                            ui.add_space(12.0);
                        }
                        ui.label(
                            egui::RichText::new("MediaHub")
                                .size(19.0)
                                .strong()
                                .color(egui::Color32::from_rgb(230, 232, 235)),
                        );
                        ui.add_space(14.0);

                        // Subtle animated loading bar
                        let bar_w = 160.0;
                        let bar_h = 3.0;
                        let (rect, _) = ui.allocate_exact_size(
                            egui::vec2(bar_w, bar_h),
                            egui::Sense::hover(),
                        );
                        ui.painter().rect_filled(
                            rect,
                            1.5,
                            egui::Color32::from_rgb(40, 42, 46),
                        );
                        let t = (elapsed * 1.8) % 1.0;
                        let seg_w = 56.0;
                        let x0 = rect.left() + (bar_w - seg_w) * t;
                        let seg_rect = egui::Rect::from_min_size(
                            egui::pos2(x0, rect.top()),
                            egui::vec2(seg_w, bar_h),
                        );
                        ui.painter().rect_filled(
                            seg_rect,
                            1.5,
                            egui::Color32::from_rgb(76, 122, 175),
                        );

                        ui.add_space(8.0);
                        ui.label(
                            egui::RichText::new("Chargement...")
                                .size(12.0)
                                .color(egui::Color32::from_rgb(139, 144, 153)),
                        );
                    });
                });
            });
    }
}

impl eframe::App for MediaHubApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.poll_background(ctx);

        if !self.splash_done {
            self.render_splash(ctx);
            return;
        }

        // ---------------- Top Bar ----------------
        egui::TopBottomPanel::top("top_bar")
            .frame(
                egui::Frame::none()
                    .fill(egui::Color32::from_rgb(31, 32, 35))
                    .inner_margin(egui::Margin::symmetric(12.0, 8.0))
                    .stroke(egui::Stroke::new(1.0_f32, egui::Color32::from_rgb(45, 48, 54))),
            )
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 6.0;
                    let resp = ui.add_sized(
                        [200.0, 26.0],
                        egui::TextEdit::singleline(&mut self.search).hint_text("Rechercher..."),
                    );
                    if resp.changed() {
                        self.rebuild_filter();
                    }

                    ui.separator();

                    let filters = [
                        (TypeFilter::All, "Tout"),
                        (TypeFilter::Images, "Images"),
                        (TypeFilter::Videos, "Vidéos"),
                        (TypeFilter::Literary, "Littéraire"),
                        (TypeFilter::Software, "Logiciels"),
                        (TypeFilter::Favorites, "Favoris"),
                    ];
                    for (f, label) in filters {
                        let active = self.type_filter == f;
                        if ui.selectable_label(active, label).clicked() {
                            self.type_filter = f;
                            self.rebuild_filter();
                        }
                    }

                    ui.separator();

                    egui::ComboBox::from_id_salt("sort_combo")
                        .selected_text(self.sort_mode.label())
                        .width(120.0)
                        .show_ui(ui, |ui| {
                            for m in [
                                SortMode::Newest,
                                SortMode::Oldest,
                                SortMode::NameAsc,
                                SortMode::Largest,
                                SortMode::Smallest,
                            ] {
                                if ui.selectable_value(&mut self.sort_mode, m, m.label()).changed() {
                                    self.rebuild_filter();
                                }
                            }
                        });

                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        let scanning = self.scan_rx.is_some();
                        let scan_btn = egui::Button::new(
                            egui::RichText::new(if scanning { "Arrêter" } else { "Analyser" })
                                .color(egui::Color32::WHITE),
                        )
                        .fill(egui::Color32::from_rgb(54, 102, 153));
                        if ui.add(scan_btn).clicked() {
                            self.begin_scan();
                        }

                        ui.menu_button("Menu ▾", |ui| {
                            if ui.button("Filtres d'affichage...").clicked() {
                                self.show_filters_dlg = true;
                                ui.close_menu();
                            }
                            if ui.button("Dossiers à analyser...").clicked() {
                                self.show_folders_dlg = true;
                                ui.close_menu();
                            }
                            ui.separator();
                            if ui.button("Annuler le dernier déplacement").clicked() {
                                self.undo_last_move();
                                ui.close_menu();
                            }
                            ui.separator();
                            if ui.button("Fonctionnement & À propos").clicked() {
                                self.show_about_dlg = true;
                                ui.close_menu();
                            }
                        });

                        if ui.button("Organiser...").clicked() {
                            if self.items.is_empty() {
                                self.notice_msg = Some(
                                    "Aucun média indexé. Lancez d'abord « Analyser ».".to_string(),
                                );
                            } else {
                                self.open_org_modal();
                            }
                        }
                    });
                });
            });

        // ---------------- Status Bar ----------------
        egui::TopBottomPanel::bottom("status_bar")
            .frame(
                egui::Frame::none()
                    .fill(egui::Color32::from_rgb(27, 28, 31))
                    .inner_margin(egui::Margin::symmetric(12.0, 5.0))
                    .stroke(egui::Stroke::new(1.0_f32, egui::Color32::from_rgb(45, 48, 54))),
            )
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let op_msg;
                    let msg = if !self.scan_status.is_empty() {
                        self.scan_status.as_str()
                    } else if let Some((d, t, lbl)) = &self.op_progress {
                        op_msg = format!("Opération {}/{} : {}", d, t, lbl);
                        op_msg.as_str()
                    } else {
                        self.status_msg.as_str()
                    };
                    ui.label(
                        egui::RichText::new(format!(
                            "{}   ({} affiché(s))",
                            msg,
                            self.filtered_indices.len()
                        ))
                        .size(12.0)
                        .color(egui::Color32::from_rgb(154, 160, 166)),
                    );

                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.add(
                            egui::Slider::new(&mut self.thumb_size, 100.0..=240.0)
                                .show_value(false),
                        );
                        ui.label(
                            egui::RichText::new("Taille")
                                .size(12.0)
                                .color(egui::Color32::from_rgb(139, 144, 153)),
                        );
                    });
                });
            });

        // ---------------- Bottom Action Bar ----------------
        egui::TopBottomPanel::bottom("action_bar")
            .frame(
                egui::Frame::none()
                    .fill(egui::Color32::from_rgb(31, 32, 35))
                    .inner_margin(egui::Margin::symmetric(12.0, 7.0))
                    .stroke(egui::Stroke::new(1.0_f32, egui::Color32::from_rgb(45, 48, 54))),
            )
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new(format!("{} sélectionné(s)", self.selected.len()))
                            .color(egui::Color32::from_rgb(154, 160, 166)),
                    );
                    if ui.button("Tout").clicked() {
                        for &i in &self.filtered_indices {
                            self.selected.insert(self.items[i].path.clone());
                        }
                    }
                    if ui.button("Aucun").clicked() {
                        self.selected.clear();
                    }

                    ui.separator();
                    ui.label("Destination :");
                    let avail = (ui.available_width() - 250.0).max(140.0);
                    let dest_hint = if cfg!(target_os = "windows") {
                        "D:\\Mes médias"
                    } else {
                        "~/MediaHub"
                    };
                    if ui
                        .add_sized(
                            [avail, 24.0],
                            egui::TextEdit::singleline(&mut self.cfg.dest)
                                .hint_text(dest_hint),
                        )
                        .changed()
                    {
                        save_json(&config_path(), &self.cfg);
                    }
                    if ui.button("Parcourir...").clicked() {
                        if let Some(p) = rfd::FileDialog::new().pick_folder() {
                            self.cfg.dest = p.to_string_lossy().into_owned();
                            save_json(&config_path(), &self.cfg);
                        }
                    }
                    if ui.button("Déplacer").clicked() {
                        self.trigger_move();
                    }
                    let copy_btn = egui::Button::new(
                        egui::RichText::new("Copier").color(egui::Color32::WHITE),
                    )
                    .fill(egui::Color32::from_rgb(54, 102, 153));
                    if ui.add(copy_btn).clicked() {
                        self.trigger_copy();
                    }
                });
            });

        // ---------------- Left Navigation Panel ----------------
        egui::SidePanel::left("nav_panel")
            .resizable(true)
            .default_width(250.0)
            .min_width(190.0)
            .max_width(380.0)
            .frame(
                egui::Frame::none()
                    .fill(egui::Color32::from_rgb(27, 28, 31))
                    .inner_margin(egui::Margin::same(10.0))
                    .stroke(egui::Stroke::new(1.0_f32, egui::Color32::from_rgb(45, 48, 54))),
            )
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new("NAVIGATION")
                            .size(11.0)
                            .strong()
                            .color(egui::Color32::from_rgb(139, 144, 153)),
                    );
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if self.nav_filter != NavFilter::None
                            && ui.small_button("Tout afficher").clicked()
                        {
                            self.nav_filter = NavFilter::None;
                            self.rebuild_filter();
                        }
                    });
                });
                ui.add_space(6.0);
                egui::ComboBox::from_id_salt("nav_mode")
                    .selected_text(self.nav_mode.label())
                    .width(ui.available_width())
                    .show_ui(ui, |ui| {
                        for m in [NavMode::Folders, NavMode::Categories, NavMode::Years] {
                            if ui.selectable_value(&mut self.nav_mode, m, m.label()).changed() {
                                self.nav_filter = NavFilter::None;
                                self.rebuild_filter();
                            }
                        }
                    });
                ui.add_space(6.0);

                egui::ScrollArea::vertical().show(ui, |ui| match self.nav_mode {
                    NavMode::Categories => {
                        for cat in Category::ALL {
                            let count = self.items.iter().filter(|i| i.cat == cat).count();
                            if count == 0 {
                                continue;
                            }
                            let sel = self.nav_filter == NavFilter::Category(cat);
                            if ui
                                .selectable_label(sel, format!("{}  ({})", cat.label(), count))
                                .clicked()
                            {
                                self.nav_filter = NavFilter::Category(cat);
                                self.rebuild_filter();
                            }
                        }
                    }
                    NavMode::Years => {
                        let mut years: HashMap<i32, usize> = HashMap::new();
                        for it in &self.items {
                            *years.entry(year_of(it.mtime)).or_insert(0) += 1;
                        }
                        let mut list: Vec<(i32, usize)> = years.into_iter().collect();
                        list.sort_by(|a, b| b.0.cmp(&a.0));
                        for (y, cnt) in list {
                            let sel = self.nav_filter == NavFilter::Year(y);
                            if ui.selectable_label(sel, format!("{}  ({})", y, cnt)).clicked() {
                                self.nav_filter = NavFilter::Year(y);
                                self.rebuild_filter();
                            }
                        }
                    }
                    NavMode::Folders => {
                        let mut dirs: HashMap<String, usize> = HashMap::new();
                        for it in &self.items {
                            *dirs.entry(it.dir.clone()).or_insert(0) += 1;
                        }
                        let mut list: Vec<(String, usize)> = dirs.into_iter().collect();
                        list.sort_by(|a, b| b.1.cmp(&a.1));
                        for (d, cnt) in list.into_iter().take(250) {
                            let short = Path::new(&d)
                                .file_name()
                                .and_then(|n| n.to_str())
                                .unwrap_or(&d);
                            let sel = self.nav_filter == NavFilter::Folder(d.clone());
                            let resp = ui.selectable_label(sel, format!("{}  ({})", short, cnt));
                            if resp.clicked() {
                                self.nav_filter = NavFilter::Folder(d);
                                self.rebuild_filter();
                            }
                        }
                    }
                });
            });

        // ---------------- Center Gallery / Welcome ----------------
        egui::CentralPanel::default()
            .frame(egui::Frame::none().fill(egui::Color32::from_rgb(24, 25, 27)))
            .show(ctx, |ui| {
                if self.items.is_empty() {
                    ui.centered_and_justified(|ui| {
                        ui.vertical_centered(|ui| {
                            ui.add_space(ui.available_height() * 0.25);
                            if let Some(tex) = &self.logo_tex {
                                ui.image((tex.id(), egui::vec2(80.0, 80.0)));
                                ui.add_space(10.0);
                            }
                            ui.label(
                                egui::RichText::new("MediaHub")
                                    .size(18.0)
                                    .strong()
                                    .color(egui::Color32::from_rgb(230, 232, 235)),
                            );
                            ui.add_space(6.0);
                            ui.label(
                                egui::RichText::new(
                                    "Retrouvez vos médias sans rien déplacer ni supprimer sans votre accord.",
                                )
                                .color(egui::Color32::from_rgb(154, 160, 166)),
                            );
                            ui.add_space(14.0);
                            ui.horizontal(|ui| {
                                ui.add_space((ui.available_width() - 240.0).max(0.0) * 0.5);
                                let b = egui::Button::new(
                                    egui::RichText::new("Analyser mes disques")
                                        .color(egui::Color32::WHITE),
                                )
                                .fill(egui::Color32::from_rgb(54, 102, 153));
                                if ui.add(b).clicked() {
                                    self.begin_scan();
                                }
                                if ui.button("Dossiers...").clicked() {
                                    self.show_folders_dlg = true;
                                }
                            });
                        });
                    });
                    return;
                }

                let avail_w = ui.available_width() - 16.0;
                let cell_w = self.thumb_size + 24.0;
                let cols = ((avail_w / cell_w).floor() as usize).max(1);
                let row_h = self.thumb_size + 46.0;
                let total_rows = self.filtered_indices.len().div_ceil(cols);

                egui::ScrollArea::vertical()
                    .auto_shrink([false, false])
                    .show_rows(ui, row_h, total_rows, |ui, row_range| {
                        for row in row_range {
                            ui.horizontal(|ui| {
                                ui.add_space(8.0);
                                for col in 0..cols {
                                    let fidx = row * cols + col;
                                    if fidx >= self.filtered_indices.len() {
                                        break;
                                    }
                                    let item_idx = self.filtered_indices[fidx];
                                    let it = &self.items[item_idx];
                                    let is_sel = self.selected.contains(&it.path);

                                    let (rect, resp) = ui.allocate_exact_size(
                                        egui::vec2(cell_w - 6.0, row_h - 6.0),
                                        egui::Sense::click(),
                                    );

                                    let bg = if is_sel {
                                        egui::Color32::from_rgb(37, 42, 50)
                                    } else if resp.hovered() {
                                        egui::Color32::from_rgb(33, 35, 40)
                                    } else {
                                        egui::Color32::TRANSPARENT
                                    };
                                    let stroke = if is_sel {
                                        egui::Stroke::new(1.2_f32, egui::Color32::from_rgb(76, 122, 175))
                                    } else {
                                        egui::Stroke::NONE
                                    };
                                    ui.painter().rect(rect, 6.0, bg, stroke);

                                    // Thumbnail area
                                    let img_rect = egui::Rect::from_min_size(
                                        rect.min + egui::vec2(8.0, 6.0),
                                        egui::vec2(rect.width() - 16.0, self.thumb_size - 8.0),
                                    );

                                    if it.kind == MediaKind::Image {
                                        if let Some(tex) = self.thumbs.get(&it.path) {
                                            let tsz = tex.size_vec2();
                                            let scale = (img_rect.width() / tsz.x)
                                                .min(img_rect.height() / tsz.y)
                                                .min(1.0);
                                            let draw_sz = tsz * scale;
                                            let draw_rect = egui::Rect::from_center_size(
                                                img_rect.center(),
                                                draw_sz,
                                            );
                                            ui.painter().image(
                                                tex.id(),
                                                draw_rect,
                                                egui::Rect::from_min_max(
                                                    egui::pos2(0.0, 0.0),
                                                    egui::pos2(1.0, 1.0),
                                                ),
                                                egui::Color32::WHITE,
                                            );
                                        } else {
                                            ui.painter().rect_filled(
                                                img_rect,
                                                4.0,
                                                egui::Color32::from_rgb(34, 36, 41),
                                            );
                                            if !self.pending_thumbs.contains(&it.path)
                                                && !self.failed_thumbs.contains(&it.path)
                                                && self.pending_thumbs.len() < 40
                                            {
                                                self.pending_thumbs.insert(it.path.clone());
                                                let _ = self.thumb_tx.send(it.path.clone());
                                            }
                                        }
                                    } else {
                                        ui.painter().rect_filled(
                                            img_rect,
                                            4.0,
                                            egui::Color32::from_rgb(34, 36, 41),
                                        );
                                        ui.painter().text(
                                            img_rect.center(),
                                            egui::Align2::CENTER_CENTER,
                                            "▶ Vidéo",
                                            egui::FontId::proportional(13.0),
                                            egui::Color32::from_rgb(154, 160, 166),
                                        );
                                    }

                                    // Filename + subtle category subtitle
                                    let title = if self.favs.contains(&it.path) {
                                        format!("★ {}", truncate_mid(&it.name, 22))
                                    } else {
                                        truncate_mid(&it.name, 24)
                                    };
                                    ui.painter().text(
                                        egui::pos2(rect.center().x, img_rect.bottom() + 10.0),
                                        egui::Align2::CENTER_CENTER,
                                        title,
                                        egui::FontId::proportional(12.0),
                                        egui::Color32::from_rgb(226, 228, 232),
                                    );
                                    if self.cfg.show_folder {
                                        let dir_short = Path::new(&it.dir)
                                            .file_name()
                                            .and_then(|n| n.to_str())
                                            .unwrap_or(&it.dir);
                                        let sub = format!(
                                            "{} · {}",
                                            truncate_mid(dir_short, 14),
                                            it.cat.short_tag()
                                        );
                                        ui.painter().text(
                                            egui::pos2(rect.center().x, img_rect.bottom() + 26.0),
                                            egui::Align2::CENTER_CENTER,
                                            sub,
                                            egui::FontId::proportional(11.0),
                                            egui::Color32::from_rgb(139, 144, 153),
                                        );
                                    }

                                    if resp.clicked() {
                                        let mods = ctx.input(|i| i.modifiers);
                                        if mods.ctrl {
                                            if is_sel {
                                                self.selected.remove(&it.path);
                                            } else {
                                                self.selected.insert(it.path.clone());
                                            }
                                        } else if mods.shift {
                                            if let Some(prev) = self.last_clicked {
                                                let (lo, hi) = if prev <= fidx {
                                                    (prev, fidx)
                                                } else {
                                                    (fidx, prev)
                                                };
                                                for k in lo..=hi {
                                                    let idx_k = self.filtered_indices[k];
                                                    self.selected
                                                        .insert(self.items[idx_k].path.clone());
                                                }
                                            }
                                        } else {
                                            self.selected.clear();
                                            self.selected.insert(it.path.clone());
                                        }
                                        self.last_clicked = Some(fidx);
                                    }
                                    if resp.double_clicked() {
                                        if it.kind == MediaKind::Image {
                                            self.viewer_idx = Some(fidx);
                                            self.viewer_tex = None;
                                        } else {
                                            open_external(&it.path);
                                        }
                                    }
                                    resp.context_menu(|ui| {
                                        if ui.button("Ouvrir dans Windows").clicked() {
                                            open_external(&it.path);
                                            ui.close_menu();
                                        }
                                        if ui.button("Afficher dans l'Explorateur").clicked() {
                                            reveal_in_explorer(&it.path);
                                            ui.close_menu();
                                        }
                                        let fav_lbl = if self.favs.contains(&it.path) {
                                            "Retirer des favoris"
                                        } else {
                                            "Ajouter aux favoris"
                                        };
                                        if ui.button(fav_lbl).clicked() {
                                            if self.favs.contains(&it.path) {
                                                self.favs.remove(&it.path);
                                            } else {
                                                self.favs.insert(it.path.clone());
                                            }
                                            save_favs(&self.favs);
                                            ui.close_menu();
                                        }
                                    });
                                }
                            });
                        }
                    });
            });

        self.render_modals(ctx);
    }
}

impl MediaHubApp {
    fn render_modals(&mut self, ctx: &egui::Context) {
        // 1. Organization proposal modal
        if let Some(mut modal) = self.org_modal.take() {
            let mut close = false;
            let mut apply = false;
            egui::Window::new("Proposition de rangement")
                .collapsible(false)
                .resizable(true)
                .default_width(640.0)
                .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
                .show(ctx, |ui| {
                    ui.label(
                        "Les logiciels et jeux sont automatiquement protégés sur place. Les projets littéraires (textes + images) restent groupés par dossier complet.",
                    );
                    ui.add_space(8.0);

                    egui::ScrollArea::vertical().max_height(260.0).show(ui, |ui| {
                        for cat in Category::ALL {
                            let list: Vec<&MediaItem> =
                                self.items.iter().filter(|i| i.cat == cat).collect();
                            if list.is_empty() {
                                continue;
                            }
                            let tot: u64 = list.iter().map(|i| i.size).sum();
                            ui.horizontal(|ui| {
                                if cat == Category::Software {
                                    let mut locked = false;
                                    ui.add_enabled(
                                        false,
                                        egui::Checkbox::new(&mut locked, cat.label()),
                                    );
                                } else {
                                    let mut checked = modal.selected_cats.contains(&cat);
                                    if ui.checkbox(&mut checked, cat.label()).changed() {
                                        if checked {
                                            modal.selected_cats.insert(cat);
                                        } else {
                                            modal.selected_cats.remove(&cat);
                                        }
                                    }
                                }
                                ui.with_layout(
                                    egui::Layout::right_to_left(egui::Align::Center),
                                    |ui| {
                                        let note = if cat == Category::Software {
                                            "Protégé sur place"
                                        } else if cat == Category::Literary {
                                            "Dossiers complets"
                                        } else {
                                            "Par catégorie"
                                        };
                                        ui.label(
                                            egui::RichText::new(format!(
                                                "{} · {} ({})",
                                                list.len(),
                                                human_size(tot),
                                                note
                                            ))
                                            .color(egui::Color32::from_rgb(139, 144, 153)),
                                        );
                                    },
                                );
                            });
                        }
                    });

                    ui.separator();
                    ui.label("Mode d'application :");
                    ui.radio_value(
                        &mut modal.mode,
                        0,
                        "Visualiser par catégories dans MediaHub (aucun fichier touché)",
                    );
                    ui.radio_value(
                        &mut modal.mode,
                        1,
                        "Copier les catégories cochées vers un dossier rangé",
                    );
                    ui.radio_value(
                        &mut modal.mode,
                        2,
                        "Déplacer en sécurité vers un dossier rangé (logiciels protégés)",
                    );

                    if modal.mode > 0 {
                        ui.horizontal(|ui| {
                            ui.label("Dossier cible :");
                            ui.text_edit_singleline(&mut modal.dest);
                            if ui.button("Parcourir...").clicked() {
                                if let Some(p) = rfd::FileDialog::new().pick_folder() {
                                    modal.dest = p.to_string_lossy().into_owned();
                                }
                            }
                        });
                    }

                    ui.add_space(10.0);
                    ui.horizontal(|ui| {
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            let acc = egui::Button::new(
                                egui::RichText::new("Accepter").color(egui::Color32::WHITE),
                            )
                            .fill(egui::Color32::from_rgb(54, 102, 153));
                            if ui.add(acc).clicked() {
                                apply = true;
                                close = true;
                            }
                            if ui.button("Refuser").clicked() {
                                self.cfg.org_declined = true;
                                save_json(&config_path(), &self.cfg);
                                self.status_msg = "Proposition de rangement refusée (ne sera plus redemandée automatiquement).".to_string();
                                close = true;
                            }
                        });
                    });
                });

            if apply {
                if modal.mode == 0 {
                    self.nav_mode = NavMode::Categories;
                    self.nav_filter = NavFilter::None;
                    self.rebuild_filter();
                    self.status_msg = "Vue par catégories appliquée.".to_string();
                } else {
                    let dest = modal.dest.trim().to_string();
                    if !dest.is_empty() {
                        self.cfg.dest = dest.clone();
                        save_json(&config_path(), &self.cfg);
                        let mut ops = Vec::new();
                        let mut lit_seen = HashSet::new();
                        for it in &self.items {
                            if it.cat == Category::Software
                                || !modal.selected_cats.contains(&it.cat)
                            {
                                continue;
                            }
                            if it.cat == Category::Literary {
                                let u = it.unit.clone().unwrap_or_else(|| it.dir.clone());
                                if lit_seen.insert(u.to_lowercase()) {
                                    ops.push(MoveOp::Dir {
                                        src_dir: u,
                                        dest_parent: Path::new(&dest)
                                            .join(Category::Literary.folder_name())
                                            .to_string_lossy()
                                            .into_owned(),
                                    });
                                }
                            } else {
                                let yr = year_of(it.mtime);
                                ops.push(MoveOp::File {
                                    src: it.path.clone(),
                                    dest_dir: Path::new(&dest)
                                        .join(it.cat.folder_name())
                                        .join(yr.to_string())
                                        .to_string_lossy()
                                        .into_owned(),
                                });
                            }
                        }
                        if !ops.is_empty() {
                            self.op_rx = Some(if modal.mode == 1 {
                                start_copy_ops(ops)
                            } else {
                                start_move_ops(ops)
                            });
                        }
                    }
                }
            } else if !close {
                self.org_modal = Some(modal);
            }
        }

        // 2. Literary unit move confirmation
        if let Some(prompt) = self.lit_prompt.take() {
            let mut keep = true;
            egui::Window::new("Projet littéraire détecté")
                .collapsible(false)
                .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
                .show(ctx, |ui| {
                    ui.label(format!(
                        "{} dossier(s) littéraire(s) concerné(s).\nPour ne rien dissocier ni casser (textes + images), déplacer le(s) dossier(s) complet(s) ?",
                        prompt.units.len()
                    ));
                    ui.add_space(10.0);
                    ui.horizontal(|ui| {
                        if ui.button("Déplacer les dossiers complets").clicked() {
                            let mut ops = Vec::new();
                            let mut seen_u = HashSet::new();
                            for it in &prompt.items {
                                if it.cat == Category::Literary {
                                    let u = it.unit.clone().unwrap_or_else(|| it.dir.clone());
                                    if seen_u.insert(u.to_lowercase()) {
                                        ops.push(MoveOp::Dir {
                                            src_dir: u,
                                            dest_parent: prompt.dest.clone(),
                                        });
                                    }
                                } else {
                                    ops.push(MoveOp::File {
                                        src: it.path.clone(),
                                        dest_dir: prompt.dest.clone(),
                                    });
                                }
                            }
                            self.op_rx = Some(start_move_ops(ops));
                            keep = false;
                        }
                        if ui.button("Annuler").clicked() {
                            keep = false;
                        }
                    });
                });
            if keep {
                self.lit_prompt = Some(prompt);
            }
        }

        // 3. Folders dialog
        if self.show_folders_dlg {
            let mut open = true;
            egui::Window::new("Dossiers à analyser")
                .open(&mut open)
                .default_width(520.0)
                .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
                .show(ctx, |ui| {
                    let mut remove_idx = None;
                    egui::ScrollArea::vertical().max_height(220.0).show(ui, |ui| {
                        for (i, f) in self.cfg.folders.iter().enumerate() {
                            ui.horizontal(|ui| {
                                ui.label(f);
                                ui.with_layout(
                                    egui::Layout::right_to_left(egui::Align::Center),
                                    |ui| {
                                        if ui.small_button("Retirer").clicked() {
                                            remove_idx = Some(i);
                                        }
                                    },
                                );
                            });
                        }
                    });
                    if let Some(i) = remove_idx {
                        self.cfg.folders.remove(i);
                        save_json(&config_path(), &self.cfg);
                    }
                    ui.add_space(6.0);
                    ui.horizontal(|ui| {
                        if ui.button("Ajouter un dossier...").clicked() {
                            if let Some(p) = rfd::FileDialog::new().pick_folder() {
                                let s = p.to_string_lossy().into_owned();
                                if !self.cfg.folders.contains(&s) {
                                    self.cfg.folders.push(s);
                                    save_json(&config_path(), &self.cfg);
                                }
                            }
                        }
                        if ui.button("Tous les disques").clicked() {
                            self.cfg.folders = all_drives();
                            save_json(&config_path(), &self.cfg);
                        }
                    });
                    if ui
                        .checkbox(
                            &mut self.cfg.include_programs,
                            "Inclure Program Files et AppData",
                        )
                        .changed()
                    {
                        save_json(&config_path(), &self.cfg);
                    }
                });
            if !open {
                self.show_folders_dlg = false;
            }
        }

        // 4. Filters dialog
        if self.show_filters_dlg {
            let mut open = true;
            let mut changed = false;
            egui::Window::new("Filtres d'affichage")
                .open(&mut open)
                .default_width(380.0)
                .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
                .show(ctx, |ui| {
                    ui.horizontal(|ui| {
                        ui.label("Taille minimale des images :");
                        egui::ComboBox::from_id_salt("min_kb")
                            .selected_text(format!("{} Ko", self.cfg.min_image_kb))
                            .show_ui(ui, |ui| {
                                for kb in [0, 50, 200, 500, 2048] {
                                    let lbl = if kb == 0 {
                                        "Toutes".to_string()
                                    } else {
                                        format!("{} Ko", kb)
                                    };
                                    if ui
                                        .selectable_value(&mut self.cfg.min_image_kb, kb, lbl)
                                        .changed()
                                    {
                                        changed = true;
                                    }
                                }
                            });
                    });
                    if ui
                        .checkbox(&mut self.cfg.hide_software, "Masquer les logiciels et jeux")
                        .changed()
                    {
                        changed = true;
                    }
                    if ui
                        .checkbox(
                            &mut self.cfg.hide_copies,
                            "Masquer les copies (même nom, même taille)",
                        )
                        .changed()
                    {
                        changed = true;
                    }
                    if ui
                        .checkbox(&mut self.cfg.show_folder, "Afficher le dossier sous le nom")
                        .changed()
                    {
                        changed = true;
                    }
                    ui.add_space(6.0);
                    if ui.button("Réinitialiser les filtres").clicked() {
                        self.cfg.min_image_kb = 0;
                        self.cfg.hide_software = false;
                        self.cfg.hide_copies = false;
                        self.type_filter = TypeFilter::All;
                        self.nav_filter = NavFilter::None;
                        self.search.clear();
                        changed = true;
                    }
                });
            if changed {
                save_json(&config_path(), &self.cfg);
                self.rebuild_filter();
            }
            if !open {
                self.show_filters_dlg = false;
            }
        }

        // 5. Image Viewer modal
        if let Some(fidx) = self.viewer_idx {
            if fidx < self.filtered_indices.len() {
                let it = self.items[self.filtered_indices[fidx]].clone();
                let mut open = true;
                egui::Window::new(&it.name)
                    .open(&mut open)
                    .default_size([860.0, 620.0])
                    .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
                    .show(ctx, |ui| {
                        ui.horizontal(|ui| {
                            if ui.button("◀ Précédent").clicked() && fidx > 0 {
                                self.viewer_idx = Some(fidx - 1);
                                self.viewer_tex = None;
                            }
                            if ui.button("Suivant ▶").clicked()
                                && fidx + 1 < self.filtered_indices.len()
                            {
                                self.viewer_idx = Some(fidx + 1);
                                self.viewer_tex = None;
                            }
                            if ui.button("Ouvrir dans Windows").clicked() {
                                open_external(&it.path);
                            }
                            if ui.button("Dossier").clicked() {
                                reveal_in_explorer(&it.path);
                            }
                            ui.label(
                                egui::RichText::new(format!(
                                    "{} · {}",
                                    human_size(it.size),
                                    it.cat.label()
                                ))
                                .color(egui::Color32::from_rgb(154, 160, 166)),
                            );
                        });
                        ui.separator();

                        let need_load = self
                            .viewer_tex
                            .as_ref()
                            .map(|(p, _)| p != &it.path)
                            .unwrap_or(true);
                        if need_load {
                            if let Some(tr) = decode_thumb(&it.path, 1400) {
                                let color = egui::ColorImage::from_rgba_unmultiplied(
                                    [tr.w, tr.h],
                                    &tr.rgba,
                                );
                                let tex = ctx.load_texture(
                                    format!("view_{}", it.path),
                                    color,
                                    egui::TextureOptions::LINEAR,
                                );
                                self.viewer_tex = Some((it.path.clone(), tex));
                            }
                        }

                        if let Some((_, tex)) = &self.viewer_tex {
                            let avail = ui.available_size();
                            let tsz = tex.size_vec2();
                            let sc = (avail.x / tsz.x).min(avail.y / tsz.y).min(1.0);
                            ui.centered_and_justified(|ui| {
                                ui.image((tex.id(), tsz * sc));
                            });
                        }
                    });
                if !open {
                    self.viewer_idx = None;
                    self.viewer_tex = None;
                }
            } else {
                self.viewer_idx = None;
            }
        }

        // 6. About & Technical Documentation dialog
        if self.show_about_dlg {
            let mut open = true;
            egui::Window::new("MediaHub — Fonctionnement et détails techniques")
                .open(&mut open)
                .collapsible(false)
                .default_width(540.0)
                .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
                .show(ctx, |ui| {
                    ui.horizontal(|ui| {
                        if let Some(tex) = &self.logo_tex {
                            ui.image((tex.id(), egui::vec2(56.0, 56.0)));
                            ui.add_space(10.0);
                        }
                        ui.vertical(|ui| {
                            ui.label(
                                egui::RichText::new("MediaHub 2.0 (Rust natif)")
                                    .size(16.0)
                                    .strong(),
                            );
                            ui.label(
                                egui::RichText::new(
                                    "Tous vos médias. Un seul endroit. — 100 % hors ligne.",
                                )
                                .color(egui::Color32::from_rgb(154, 160, 166)),
                            );
                        });
                    });
                    ui.separator();

                    egui::ScrollArea::vertical().max_height(340.0).show(ui, |ui| {
                        ui.label(egui::RichText::new("1. Analyse en lecture seule").strong());
                        ui.label(
                            "L'analyse parcourt les dossiers configurés sans jamais modifier, renommer ou supprimer vos fichiers. Les dossiers système (Windows, Program Files, AppData, node_modules, .git, /proc, /sys, Library…) sont ignorés par défaut.",
                        );
                        ui.add_space(8.0);

                        ui.label(egui::RichText::new("2. Classification contextuelle intelligente").strong());
                        ui.label(
                            "• Logiciels & Jeux (Protégé) : détecte les dossiers contenant des exécutables, bibliothèques ou code (.exe, .dll, .py, .js, etc.) ou des ressources applicatives. Ces éléments sont verrouillés : ils ne peuvent pas être déplacés pour ne jamais casser un logiciel.\n\
                             • Littéraire / Romans : détecte les documents littéraires (.epub, .mobi, .docx, .odt, .pdf, .txt, .md hors README/LICENSE) et les dossiers littéraires. Toutes les images et sous-dossiers associés restent groupés avec le projet comme une unité complète.\n\
                             • Photos personnelles, Vidéos et Divers / Captures : classés automatiquement selon le type, le nom et la taille.",
                        );
                        ui.add_space(8.0);

                        ui.label(egui::RichText::new("3. Proposition de rangement").strong());
                        ui.label(
                            "MediaHub peut proposer un classement par catégories (virtuel ou physique) après l'analyse ou via « Organiser... ». Si vous cliquez sur « Refuser », la proposition ne réapparaîtra plus automatiquement.",
                        );
                        ui.add_space(8.0);

                        ui.label(egui::RichText::new("4. Déplacement sécurisé et annulation").strong());
                        ui.label(
                            "Chaque déplacement copie d'abord le fichier vers la destination, vérifie que la taille en octets est identique, renomme automatiquement en cas de collision (« nom (2).ext »), puis supprime l'original. Les projets littéraires sont déplacés en dossiers complets. Le dernier déplacement peut être annulé via « Menu ▾ → Annuler le dernier déplacement ».",
                        );
                        ui.add_space(8.0);

                        ui.label(egui::RichText::new("5. Stockage local").strong());
                        ui.label(
                            "Configuration, index, favoris et historique des déplacements sont enregistrés localement dans :\n\
                             • Windows : %APPDATA%\\MediaHub\\\n\
                             • macOS : ~/Library/Application Support/MediaHub/\n\
                             • Linux : ~/.local/share/MediaHub/",
                        );
                    });
                });
            if !open {
                self.show_about_dlg = false;
            }
        }

        // 7. Notice dialog
        if let Some(msg) = self.notice_msg.clone() {
            let mut close = false;
            egui::Window::new("MediaHub")
                .collapsible(false)
                .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
                .show(ctx, |ui| {
                    ui.label(&msg);
                    ui.add_space(8.0);
                    if ui.button("OK").clicked() {
                        close = true;
                    }
                });
            if close {
                self.notice_msg = None;
            }
        }
    }
}

fn decode_thumb(path: &str, max_dim: u32) -> Option<ThumbResult> {
    let img = image::open(path).ok()?;
    let thumb = img.thumbnail(max_dim, max_dim);
    let rgba = thumb.into_rgba8();
    let (w, h) = rgba.dimensions();
    Some(ThumbResult {
        path: path.to_string(),
        rgba: rgba.into_raw(),
        w: w as usize,
        h: h as usize,
    })
}

fn truncate_mid(s: &str, max_chars: usize) -> String {
    let chars: Vec<char> = s.chars().collect();
    if chars.len() <= max_chars {
        return s.to_string();
    }
    let keep = (max_chars.saturating_sub(3)) / 2;
    let head: String = chars[..keep].iter().collect();
    let tail: String = chars[chars.len() - keep..].iter().collect();
    format!("{}...{}", head, tail)
}

fn year_of(epoch_secs: i64) -> i32 {
    // Civil date calculation from Unix days
    let days = epoch_secs.div_euclid(86_400) + 719_468;
    let era = if days >= 0 { days } else { days - 146_096 } / 146_097;
    let doe = days - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let m = mp + if mp < 10 { 3 } else { -9 };
    (y + if m <= 2 { 1 } else { 0 }) as i32
}

fn epoch_now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
}

fn apply_sober_theme(ctx: &egui::Context) {
    let mut visuals = egui::Visuals::dark();
    visuals.window_fill = egui::Color32::from_rgb(31, 32, 35);
    visuals.panel_fill = egui::Color32::from_rgb(24, 25, 27);
    visuals.extreme_bg_color = egui::Color32::from_rgb(36, 38, 42);
    visuals.widgets.noninteractive.bg_fill = egui::Color32::from_rgb(31, 32, 35);
    visuals.widgets.noninteractive.bg_stroke =
        egui::Stroke::new(1.0_f32, egui::Color32::from_rgb(45, 48, 54));
    visuals.widgets.inactive.bg_fill = egui::Color32::from_rgb(38, 40, 45);
    visuals.widgets.inactive.bg_stroke =
        egui::Stroke::new(1.0_f32, egui::Color32::from_rgb(53, 56, 63));
    visuals.widgets.hovered.bg_fill = egui::Color32::from_rgb(46, 49, 55);
    visuals.widgets.active.bg_fill = egui::Color32::from_rgb(54, 102, 153);
    visuals.selection.bg_fill = egui::Color32::from_rgb(54, 102, 153);
    visuals.window_rounding = egui::Rounding::same(6.0);
    visuals.widgets.inactive.rounding = egui::Rounding::same(5.0);
    visuals.widgets.hovered.rounding = egui::Rounding::same(5.0);
    visuals.widgets.active.rounding = egui::Rounding::same(5.0);
    ctx.set_visuals(visuals);
}
