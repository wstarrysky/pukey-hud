use crate::{
    atomic,
    cards::{Card, Slot, NAMES},
    runner::{self, Goal, Plan, Update},
    tavern::{self, *},
    watch::{View as Observation, Watch},
    Res,
};
use eframe::egui::{self as eg, *};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
    sync::mpsc::{self, Receiver},
    time::Duration,
};

fn label(t: impl Into<String>, size: f32, c: Color32) -> RichText {
    RichText::new(t).color(c).size(size)
}
fn panel() -> Frame {
    Frame::new()
        .fill(PANEL)
        .stroke(Stroke::new(1., BORDER))
        .corner_radius(5)
        .inner_margin(17)
}
fn button(ui: &mut Ui, name: &str, active: bool, w: f32) -> bool {
    let (fill, text) = if active {
        (
            if matches!(name, "停止对战" | "停止等待") {
                PEACH
            } else {
                HOT
            },
            INK,
        )
    } else {
        (SOFT, TEXT)
    };
    let response = ui.add_sized(
        [w, 35.],
        Button::new(label(name, 15., text).strong())
            .fill(if active { Color32::TRANSPARENT } else { fill })
            .stroke(if active {
                Stroke::NONE
            } else {
                Stroke::new(1., BORDER)
            })
            .corner_radius(4),
    );
    let p = ui.painter();
    if active {
        brush(
            p,
            response.rect,
            if response.hovered() { ROSE } else { fill },
        );
        p.text(
            response.rect.center(),
            Align2::CENTER_CENTER,
            name,
            FontId::proportional(15.),
            INK,
        );
    } else if response.hovered() {
        p.rect_stroke(response.rect, 4., Stroke::new(1., ROSE), StrokeKind::Inside);
    }
    response.clicked()
}
fn below_header(ui: &mut Ui, reason: Option<&str>) -> Option<Rect> {
    // Keep the content below the 78-point glass header, including on narrow windows.
    ui.add_space(24.);
    let reason = reason?;
    Some(
        panel()
            .inner_margin(Margin::symmetric(13, 9))
            .show(ui, |ui| {
                ui.horizontal_top(|ui| {
                    ui.label(label("等待实时局面", 15., TEAL).strong());
                    ui.add(Label::new(label(reason, 15., TEXT)).wrap());
                });
            })
            .response
            .rect,
    )
}

fn open(dir: &Path) {
    if dir.is_dir() {
        let _ = Command::new("explorer.exe").arg(dir).spawn();
    }
}
fn observe_manually(preview: bool, driving: bool, closing: bool) -> bool {
    !preview && !driving && !closing
}

fn advice_strip(ui: &mut Ui, view: Observation) {
    ui.horizontal(|ui| {
        ui.label(label("实时建议 · 手动操作", 15., TEAL).strong())
            .on_hover_text("内置强进攻 · 仅观察公开局面，不发送操作");
        match view {
            Observation::Idle(reason) => {
                ui.add(Label::new(label(reason.as_ref(), 15., NOTE)).truncate());
            }
            Observation::Live(a) => {
                if let (Some(n), Some(t)) = (a.hud["round"].as_u64(), a.hud["turn"].as_u64()) {
                    ui.label(label(format!("第 {n} 场 · 第 {t} 回合"), 14., PEACH));
                }
                let action = a.hud["message"].as_str().unwrap_or_default();
                ui.add(Label::new(label(action, 16., TEXT).strong()).truncate())
                    .on_hover_text(a.frame["decision"]["reason"].as_str().unwrap_or(action));
            }
        }
    });
}
fn read(p: impl AsRef<Path>) -> Value {
    fs::read(p)
        .ok()
        .and_then(|s| serde_json::from_slice(&s).ok())
        .unwrap_or_default()
}
fn count(root: &Path) -> Vec<(PathBuf, Value, usize, usize)> {
    let Ok(all) = fs::read_dir(root.join("runs")) else {
        return vec![];
    };
    let mut rows = vec![];
    for item in all.flatten() {
        let dir = item.path();
        let r = read(dir.join("batch.json"));
        if r.is_null() {
            continue;
        }
        let mut wins = 0;
        let mut total = 0;
        if let Ok(log) = fs::read_to_string(dir.join("results.jsonl")) {
            for line in log.lines() {
                if let Ok(data) = serde_json::from_str::<Value>(line) {
                    if matches!(
                        data["result"]["outcome"].as_str(),
                        Some("win" | "loss" | "draw")
                    ) {
                        total += 1;
                        if data["result"]["outcome"] == "win" {
                            wins += 1
                        }
                    }
                }
            }
        }
        rows.push((dir, r, wins, total))
    }
    rows.sort_by(|a, b| b.0.cmp(&a.0));
    rows
}
struct Desk {
    root: PathBuf,
    slots: [Slot; 3],
    selected: usize,
    art: TextureHandle,
    glass: TextureHandle,
    about: bool,
    update: Option<Receiver<String>>,
    update_text: String,
    opacity: u8,
    motion: bool,
    appearance: bool,
    count: u32,
    goal: Goal,
    budget: u32,
    probe: Value,
    status: String,
    error: bool,
    confirm: bool,
    history: bool,
    rx: Option<Receiver<Update>>,
    cancel_wait: Option<mpsc::Sender<()>>,
    batch: Option<PathBuf>,
    closing: bool,
    stop: bool,
    records: Vec<(PathBuf, Value, usize, usize)>,
    preview: Option<PathBuf>,
    challenge: Option<runner::Challenge>,
    challenge_dir: Option<PathBuf>,
    hud: Option<crate::hud::ChallengeHud>,
    observer: Option<Watch>,
    hud_enabled: bool,
    panel: crate::panel::Controller,
    native: bool,
    graph: crate::decision::Graph,
    frames: u32,
}
impl Desk {
    fn new(
        cc: &eframe::CreationContext,
        root: PathBuf,
        preview: Option<PathBuf>,
        challenge: Option<runner::Challenge>,
        open_panel: bool,
    ) -> Self {
        let ctx = &cc.egui_ctx;
        let mut fonts = FontDefinitions::default();
        let windows =
            PathBuf::from(std::env::var_os("WINDIR").unwrap_or_else(|| "C:\\Windows".into()))
                .join("Fonts");
        if let Some(bytes) = [
            "msyh.ttc",
            "Deng.ttf",
            "simhei.ttf",
            "NotoSansSC-VF.ttf",
            "simsun.ttc",
        ]
        .iter()
        .find_map(|s| fs::read(windows.join(s)).ok())
        {
            fonts
                .font_data
                .insert("chinese".into(), FontData::from_owned(bytes).into());
            for family in [FontFamily::Proportional, FontFamily::Monospace] {
                fonts
                    .families
                    .get_mut(&family)
                    .unwrap()
                    .push("chinese".into())
            }
        }
        ctx.set_theme(Theme::Dark);
        ctx.set_fonts(fonts);
        let mut style = (*ctx.style()).clone();
        if preview.is_some() {
            style.animation_time = 0.;
        }
        style.visuals = Visuals::dark();
        style.visuals.panel_fill = BG;
        style.visuals.window_fill = PANEL;
        style.visuals.override_text_color = Some(TEXT);
        style.visuals.widgets.noninteractive.bg_stroke = Stroke::new(1., BORDER);
        style.visuals.selection.bg_fill = Color32::from_rgb(138, 33, 80);
        style.visuals.selection.stroke = Stroke::new(1.5, TEXT);
        style.visuals.extreme_bg_color = BG;
        style.visuals.faint_bg_color = SOFT;
        for (w, c) in [
            (&mut style.visuals.widgets.inactive, SOFT),
            (
                &mut style.visuals.widgets.hovered,
                Color32::from_rgb(98, 42, 74),
            ),
            (
                &mut style.visuals.widgets.active,
                Color32::from_rgb(135, 40, 83),
            ),
        ] {
            w.bg_fill = c;
            w.weak_bg_fill = c;
            w.fg_stroke = Stroke::new(1.5, TEXT);
            w.bg_stroke = Stroke::new(1., BORDER);
        }
        style.spacing.item_spacing = vec2(10., 9.);
        style.spacing.button_padding = vec2(10., 6.);
        style
            .text_styles
            .insert(TextStyle::Body, FontId::proportional(15.));
        style
            .text_styles
            .insert(TextStyle::Button, FontId::proportional(15.));
        ctx.set_style(style);
        let (art, glass) = tavern::load(ctx);
        let prefs = read(root.join("appearance.json"));
        let mut status =
            String::from("进入当前关卡的第一回合酒单，点击「检测游戏」确认关卡与场次。");
        let mut error = false;
        let slots = std::array::from_fn(|i| {
            Slot::load(&root.join("slots"), i).unwrap_or_else(|e| {
                status = format!("{}插槽读取失败，请重新导入。{e}", NAMES[i]);
                error = true;
                Slot::default()
            })
        });
        let selected = read(root.join("settings.json"))["selected"]
            .as_u64()
            .unwrap_or(0)
            .min(2) as usize;
        Self {
            slots,
            selected,
            art,
            glass,
            about: preview.is_some() && prefs["preview_about"] == true,
            update: None,
            update_text: String::new(),
            opacity: prefs["hud_opacity"].as_u64().unwrap_or(88).clamp(30, 100) as u8,
            motion: prefs["motion"].as_bool().unwrap_or(true),
            appearance: preview.is_some() && prefs["preview_hud"] == true,
            count: 1,
            goal: Goal::default(),
            budget: 0,
            probe: Value::Null,
            status,
            error,
            confirm: false,
            history: false,
            rx: None,
            cancel_wait: None,
            batch: None,
            closing: false,
            stop: false,
            records: count(&root),
            root,
            preview,
            challenge,
            challenge_dir: None,
            hud: None,
            observer: None,
            hud_enabled: prefs["hud_enabled"].as_bool().unwrap_or(true),
            panel: crate::panel::Controller::new(false),
            native: open_panel,
            graph: Default::default(),
            frames: 0,
        }
    }
    fn message(&mut self, s: impl Into<String>, error: bool) {
        self.status = s.into();
        self.error = error;
    }
    fn change(&mut self, c: Option<Card>) -> Res<()> {
        let i = self.selected;
        if let Some(v) = &c {
            v.validate(i)?;
            runner::verify(&self.root, v)?
        }
        self.slots[i].replace(&self.root.join("slots"), i, c)?;
        self.budget = 0;
        self.confirm = false;
        self.message(
            if self.slots[i].active.is_some() {
                "卡片已通过公开回放检查，已保存。"
            } else {
                "已拔出，使用「回退」可恢复。"
            },
            false,
        );
        Ok(())
    }
    fn load(&mut self) {
        let dir = std::env::current_exe()
            .unwrap()
            .parent()
            .unwrap()
            .join("cards");
        if let Some(path) = rfd::FileDialog::new()
            .set_title("选择策略卡")
            .set_directory(dir)
            .add_filter("JSON", &["json"])
            .pick_file()
        {
            let result = Card::import(&path, self.selected).and_then(|v| self.change(Some(v)));
            if let Err(e) = result {
                self.message(format!("导入失败，原卡已保留。{e}"), true)
            }
        }
    }
    fn probe(&mut self) {
        self.confirm = false;
        self.probe = Value::Null;
        self.batch = None;
        let root = self.root.clone();
        let (tx, rx) = mpsc::channel();
        self.rx = Some(rx);
        self.message("正在检测游戏窗口和版本…", false);
        std::thread::spawn(move || {
            let _ = tx.send(match runner::invoke("probe", &root, &json!({})) {
                Ok(v) => Update::Probe(v),
                Err(e) => Update::Failure(e.to_string()),
            });
        });
    }
    fn start(&mut self) -> Res<()> {
        if !self.goal.can_play(&self.probe) {
            return Err("此目标不允许当前关卡自动对战。".into());
        }
        let card = self.slots[self.selected]
            .active
            .clone()
            .ok_or("请先插入策略卡")?;
        runner::verify(&self.root, &card)?;
        let root = runner::create_batch(&self.root.join("runs"))?;
        let plan = Plan {
            root: root.clone(),
            card,
            count: self.count,
            budget: self.budget,
            initial: self.probe.clone(),
            goal: self.goal,
        };
        self.observer = None;
        self.graph = Default::default();
        self.batch = Some(root);
        self.stop = false;
        let (tx, rx) = mpsc::channel();
        self.rx = Some(rx);
        self.message("正在复核起始场次…", false);
        std::thread::spawn(move || {
            let end = plan.run(&tx);
            let text = match &end {
                Ok(s) => s.to_owned(),
                Err(e) => e.to_string(),
            };
            let _ = atomic(
                &plan.root.join("end.json"),
                &json!({"finished":chrono::Local::now().to_rfc3339(),"error":end.is_err(),"message":text}),
            );
            let _ = tx.send(if end.is_ok() {
                Update::Done(text)
            } else {
                Update::Failure(text)
            });
        });
        Ok(())
    }
    fn resume_challenge(&mut self) -> Res<()> {
        if self.rx.is_some() || self.closing {
            return Err("请等待当前任务结束".into());
        }
        let root = runner::Challenge::directory(&self.root)?;
        let was_stopped = runner::Challenge::empty_stop(&root)?;
        self.history = false;
        self.confirm = false;
        self.challenge_dir = Some(root.clone());
        self.probe = Value::Null;
        let (cancel, cancelled) = mpsc::channel();
        self.cancel_wait = Some(cancel);
        let (tx, rx) = mpsc::channel();
        self.rx = Some(rx);
        self.message("正在核对游戏进程、挑战进度及接续位置…", false);
        std::thread::spawn(move || {
            let update = match runner::Challenge::wait_for_resume(
                &root,
                was_stopped,
                &tx,
                &cancelled,
                runner::invoke,
            ) {
                Ok(request) => Update::Resume(request, was_stopped),
                Err(e) => Update::Failure(format!("不能恢复驾驶。{e}")),
            };
            let _ = tx.send(update);
        });
        Ok(())
    }
    fn begin_challenge(&mut self, request: runner::Challenge) -> Res<()> {
        let root = runner::Challenge::directory(&self.root)?;
        self.history = false;
        self.native = true;
        self.observer = None;
        self.graph.begin();
        self.batch = Some(root.clone());
        self.challenge_dir = Some(root.clone());
        self.hud = Some(crate::hud::ChallengeHud::new(request.pid, &root));
        let (tx, rx) = mpsc::channel();
        self.rx = Some(rx);
        self.message(
            format!("正在核对第 {} 场的公开局面和记录…", request.round),
            false,
        );
        std::thread::spawn(move || {
            let update = match request.run(&root, runner::invoke) {
                Ok(message) => Update::Done(message),
                Err(e) => Update::Failure(e.to_string()),
            };
            let _ = tx.send(update);
        });
        Ok(())
    }
    fn about_window(&mut self, ctx: &Context) {
        if !self.about {
            return;
        }
        if let Some(rx) = &self.update {
            match rx.try_recv() {
                Ok(text) => {
                    self.update_text = text;
                    self.update = None;
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.update_text = "检查中断，请稍后重试".into();
                    self.update = None;
                }
                Err(mpsc::TryRecvError::Empty) => {
                    ctx.request_repaint_after(Duration::from_millis(100))
                }
            }
        }
        let mut open = true;
        Window::new("关于对战助手")
            .open(&mut open)
            .anchor(Align2::CENTER_CENTER, Vec2::ZERO)
            .resizable(false)
            .collapsible(false)
            .show(ctx, |ui| {
                ui.set_width(412.);
                Frame::new().inner_margin(12).show(ui, |ui| {
                    ui.horizontal(|ui| {
                        crest(ui);
                        ui.vertical(|ui| {
                            ui.label(label("PUKEY Desk", 23., TEXT).strong());
                            ui.label(label(
                                concat!("v", env!("CARGO_PKG_VERSION"), "   ·   Windows x64"),
                                14.,
                                PEACH,
                            ));
                        });
                    });
                    ui.add_space(6.);
                    ui.label(label("对战决策、悬浮 HUD 与本地回放", 15., NOTE));
                    ui.separator();
                    ui.visuals_mut().hyperlink_color = ROSE;
                    ui.hyperlink_to(
                        "GitHub   ·   wstarrysky/pukey-hud  ↗",
                        "https://github.com/wstarrysky/pukey-hud",
                    );
                    ui.horizontal(|ui| {
                        ui.hyperlink_to(
                            "功能说明书  ↗",
                            "https://github.com/wstarrysky/pukey-hud/blob/main/desktop/README.md",
                        );
                        ui.hyperlink_to(
                            "发行记录  ↗",
                            "https://github.com/wstarrysky/pukey-hud/releases",
                        );
                    });
                    ui.add_space(6.);
                    ui.horizontal(|ui| {
                        if ui
                            .add_enabled_ui(self.update.is_none(), |ui| {
                                button(ui, "检查更新", true, 106.)
                            })
                            .inner
                        {
                            let (tx, rx) = mpsc::channel();
                            let root = self.root.clone();
                            self.update = Some(rx);
                            self.update_text = "正在连接 GitHub…".into();
                            std::thread::spawn(move || {
                                let text = runner::invoke(
                                    "updates",
                                    &root,
                                    &json!({"version":env!("CARGO_PKG_VERSION")}),
                                )
                                .ok()
                                .and_then(|r| r["message"].as_str().map(str::to_owned))
                                .unwrap_or_else(|| "暂时无法检查更新，请稍后重试".into());
                                let _ = tx.send(text);
                            });
                        }
                        ui.label(label(&self.update_text, 14., PEACH));
                    });
                    ui.label(label(
                        "手动查询 GitHub 发行记录，不上传对局数据，不自动安装。",
                        13.,
                        NOTE,
                    ));
                });
            });
        self.about = open;
    }

    fn appearance_window(&mut self, ctx: &Context) {
        if !self.appearance {
            return;
        }
        let old = (self.opacity, self.hud_enabled, self.motion);
        let mut open = true;
        Window::new("HUD 与外观")
            .id(Id::new("appearance"))
            .open(&mut open)
            .anchor(Align2::CENTER_CENTER, Vec2::ZERO)
            .resizable(false)
            .collapsible(false)
            .show(ctx, |ui| {
                ui.set_width(396.);
                ui.horizontal(|ui| {
                    ui.checkbox(&mut self.hud_enabled, "手动与挑战悬浮 HUD");
                    ui.separator();
                    ui.checkbox(&mut self.motion, "界面动效");
                });
                ui.label(label("悬浮预览   /   示例局面", 14., PEACH));
                let r = Rect::from_min_size(ui.cursor().min, vec2(396., 208.));
                ui.painter().image(
                    self.art.id(),
                    r,
                    Rect::from_min_max(pos2(0.04, 0.10), pos2(0.59, 0.53)),
                    Color32::WHITE,
                );
                Frame::new()
                    .inner_margin(Margin::symmetric(9, 5))
                    .show(ui, |ui| crate::hud::preview(ui, self.opacity));
                ui.horizontal(|ui| {
                    ui.label(label("底板不透明度", 15., TEXT));
                    ui.spacing_mut().slider_width = 190.;
                    ui.add(
                        Slider::new(&mut self.opacity, 30..=100)
                            .suffix("%")
                            .clamping(SliderClamping::Always),
                    );
                });
                ui.horizontal(|ui| {
                    if button(ui, "轻透  40%", false, 112.) {
                        self.opacity = 40;
                    }
                    if button(ui, "默认  88%", false, 112.) {
                        self.opacity = 88;
                    }
                    if button(ui, "实色  100%", false, 122.) {
                        self.opacity = 100;
                    }
                });
            });
        self.appearance = open;
        if old != (self.opacity, self.hud_enabled, self.motion) {
            self.persist_look();
        }
    }
    fn persist_look(&mut self) {
        if self.preview.is_none() {
            if let Err(e) = atomic(
                &self.root.join("appearance.json"),
                &json!({"hud_enabled":self.hud_enabled,"hud_opacity":self.opacity,"motion":self.motion}),
            ) {
                self.message(format!("外观设置保存失败 · {e}"), true);
            }
        }
    }
    fn decision_view(&mut self, ui: &mut Ui) {
        let running = self.hud.is_some() && !self.stop && !self.closing;
        let root = self.root.join("runs/fair99");
        ui.horizontal(|ui| {
            ui.label(label("关键决策路径", 20., TEXT).strong());
            if self.hud.is_some() || self.observer.is_some() {
                if ui.checkbox(&mut self.hud_enabled, "悬浮 HUD").changed() {
                    self.persist_look();
                }
            }
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if ui
                    .add_sized(
                        [143., 35.],
                        Button::new(label(self.panel.caption(), 15., TEAL))
                            .fill(PANEL)
                            .corner_radius(8),
                    )
                    .on_hover_text("在浏览器中打开完整监控、历史回放和知识图谱")
                    .clicked()
                {
                    self.panel.request();
                    ui.ctx().request_repaint();
                }
            });
        });
        if self.cancel_wait.is_none()
            && (self.error || self.stop || (self.challenge_dir.is_some() && !running))
        {
            ui.label(label(
                &self.status,
                14.,
                if self.error { PEACH } else { NOTE },
            ));
        }
        let idle = if let Some(observer) = &self.observer {
            match observer.shared.view() {
                Observation::Live(a) => {
                    self.graph.observe(&a);
                    None
                }
                Observation::Idle(reason) => Some(reason),
            }
        } else if self.preview.is_none() && !running {
            Some("等待对战任务结束".into())
        } else {
            None
        };
        if let Some(reason) = idle {
            self.graph = Default::default();
            let area = Rect::from_min_size(ui.cursor().min, vec2(ui.available_width(), 153.));
            banner(ui, area, &self.art, self.motion);
            Frame::new().inner_margin(20).show(ui, |ui| {
                ui.set_min_height(113.);
                ui.set_width(area.width() * 0.57);
                ui.label(
                    label(
                        if self.batch.is_some() {
                            "实时建议暂挂"
                        } else {
                            "实时建议 · 手动操作"
                        },
                        18.,
                        TEAL,
                    )
                    .strong(),
                );
                ui.label(label(reason.as_ref(), 19., TEXT));
                ui.label(label("识别到可操作局面后自动显示建议。", 15., NOTE));
            });
            return;
        }
        self.graph.hero(ui, &root, &self.art, self.motion, running);
        self.graph.show(ui, &root, running && !self.stop);
    }
    fn challenge_controls(&mut self, ui: &mut Ui) {
        let dir = self.challenge_dir.clone().unwrap();
        let progress = self
            .hud
            .as_ref()
            .filter(|_| !self.stop)
            .map(crate::hud::ChallengeHud::read)
            .unwrap_or_default();
        let busy = self.rx.is_some();
        let area = Rect::from_min_size(ui.cursor().min, vec2(ui.available_width(), 225.));
        banner(ui, area, &self.art, self.motion);
        Frame::new().inner_margin(17).show(ui, |ui| {
            ui.set_width(area.width() * 0.59);
            ui.set_min_height(192.);
            ui.label(label("挑战模式   /   全实打 99 场", 23., TEXT).strong());
            ui.label(label(
                "内置强进攻   ·   每场换酒与换规则预算 2400 枚",
                15.,
                NOTE,
            ));
            ui.separator();
            if busy {
                if let Some(n) = progress["round"].as_u64() {
                    let t = progress["turn"].as_u64().unwrap_or(0);
                    let turn = if t > 0 {
                        format!("  ·  第 {t} 回合")
                    } else {
                        String::new()
                    };
                    ui.label(label(format!("第 {n} 场{turn}"), 21., TEAL));
                }
                if let Some(action) = progress["message"].as_str() {
                    ui.label(label(action, 17., TEXT));
                }
            }
            if self.cancel_wait.is_none()
                && (!busy || self.stop || !progress["message"].is_string())
            {
                ui.label(label(
                    &self.status,
                    16.,
                    if self.error { PEACH } else { NOTE },
                ));
            }
            ui.add_space(12.);
            ui.horizontal(|ui| {
                if self.batch.is_some() || self.observer.is_some() {
                    if ui.checkbox(&mut self.hud_enabled, "悬浮 HUD").changed() {
                        self.persist_look();
                    }
                }
                if button(ui, "打开挑战记录", false, 148.) {
                    open(&dir)
                }
                if !busy && button(ui, "返回控制台", false, 134.) {
                    self.challenge_dir = None;
                }
            });
        });
    }
    fn stop(&mut self) {
        if let Some(cancel) = self.cancel_wait.take() {
            // Discard even a ready result queued before this click. A future
            // request owns a new channel and cannot receive stale updates.
            self.rx = None;
            let _ = cancel.send(());
            self.message("已停止等待，未接管游戏。", false);
            return;
        }
        if let Some(root) = &self.batch {
            if let Err(e) = fs::File::create_new(root.join("STOP")) {
                if e.kind() != std::io::ErrorKind::AlreadyExists {
                    self.message(format!("停止标记写入失败 · {e}"), true);
                    return;
                }
            }
            self.stop = true;
            self.message("正在停止，保留已经写入的记录…", false)
        }
    }
    fn tick(&mut self, ctx: &Context) {
        if self.rx.is_none() {
            return;
        }
        ctx.request_repaint_after(Duration::from_millis(120));
        if ctx.input(|i| i.viewport().close_requested()) {
            if self.cancel_wait.is_some() {
                self.stop();
                return;
            }
            ctx.send_viewport_cmd(ViewportCommand::CancelClose);
            self.closing = true;
            self.stop()
        }
        loop {
            match self.rx.as_ref().unwrap().try_recv() {
                Ok(Update::Info(s)) => self.message(s, false),
                Ok(Update::Resume(request, was_stopped)) => {
                    if self.cancel_wait.take().is_some() && !self.closing && !self.stop {
                        let start = runner::Challenge::directory(&self.root)
                            .and_then(|root| {
                                if runner::Challenge::empty_stop(&root)? != was_stopped {
                                    return Err("停止标记已变化，未接管".into());
                                }
                                runner::Challenge::resume_after_probe(&root, was_stopped)
                            })
                            .and_then(|()| self.begin_challenge(request));
                        if let Err(e) = start {
                            self.message(format!("不能恢复驾驶。{e}"), true);
                        }
                    }
                }
                Ok(Update::Probe(v)) => {
                    if !self.goal.available(&v) {
                        self.goal = Goal::default();
                    }
                    if !self.goal.can_repeat(&v) {
                        self.count = 1;
                    }
                    self.message(
                        v["message"].as_str().unwrap_or("已检测"),
                        v["ready"] != true,
                    );
                    self.probe = v
                }
                Ok(Update::Done(s)) => self.message(s, false),
                Ok(Update::Failure(s)) => self.message(s, true),
                Err(mpsc::TryRecvError::Empty) => break,
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.rx = None;
                    self.cancel_wait = None;
                    self.records = count(&self.root);
                    if self.batch.is_some() {
                        self.probe = Value::Null;
                    }
                    if self.probe.is_null() {
                        self.count = 1;
                        if !self.goal.available(&self.probe) {
                            self.goal = Goal::default();
                        }
                    }
                    self.batch = None;
                    self.hud = None;
                    self.stop = false;
                    if self.closing {
                        ctx.send_viewport_cmd(ViewportCommand::Close)
                    }
                    break;
                }
            }
        }
    }
    fn rack(&mut self, ui: &mut Ui) {
        ui.label(label("策略卡槽", 19., TEXT).strong());
        ui.add_space(4.);
        for (i, name) in NAMES.iter().enumerate() {
            let sel = i == self.selected;
            let item = &self.slots[i].active;
            let (rect, res) =
                ui.allocate_exact_size(vec2(ui.available_width(), 87.), Sense::click());
            let p = ui.painter();
            let at = rect.min;
            let accent = if sel { ROSE } else { NOTE };
            let fill = if sel {
                Color32::from_rgb(79, 25, 51)
            } else if res.hovered() {
                SOFT
            } else {
                PANEL
            };
            p.rect(
                rect,
                4.,
                fill,
                Stroke::new(1., if sel { ROSE } else { BORDER }),
                StrokeKind::Inside,
            );
            p.text(
                at + vec2(16., 17.),
                Align2::LEFT_TOP,
                format!("0{}", i + 1),
                FontId::monospace(16.),
                accent,
            );
            p.text(
                at + vec2(50., 13.),
                Align2::LEFT_TOP,
                *name,
                FontId::proportional(19.),
                if sel { ROSE } else { TEXT },
            );
            let title = item
                .as_ref()
                .map(|c| c.name.as_str())
                .unwrap_or("空槽 · 点击后导入");
            let title = if title.chars().count() > 15 {
                format!("{}…", title.chars().take(14).collect::<String>())
            } else {
                title.to_owned()
            };
            p.text(
                at + vec2(17., 51.),
                Align2::LEFT_TOP,
                title,
                FontId::proportional(14.),
                NOTE,
            );
            let center = rect.right_top() + vec2(-26., 26.);
            p.circle_stroke(center, 7., Stroke::new(1.5, accent));
            if sel {
                diamond(p, center, 5., PEACH);
                p.rect_filled(
                    Rect::from_min_size(rect.min, vec2(4., rect.height())),
                    2.,
                    HOT,
                );
            }
            if res.on_hover_cursor(CursorIcon::PointingHand).clicked() {
                self.selected = i;
                self.budget = 0;
                self.confirm = false;
                if let Err(e) = atomic(&self.root.join("settings.json"), &json!({"selected":i})) {
                    self.message(e.to_string(), true)
                }
            }
        }
        ui.add_space(4.);
        let i = self.selected;
        let old = self.slots[i].previous.clone();
        let active = self.slots[i].active.is_some();
        ui.horizontal(|ui| {
            if button(
                ui,
                if active {
                    "更换卡片"
                } else {
                    "插入卡片"
                },
                false,
                109.,
            ) {
                self.load()
            }
            ui.add_enabled_ui(old.is_some(), |ui| {
                if button(ui, "回退", false, 60.) {
                    if let Err(e) = self.change(old) {
                        self.message(e.to_string(), true)
                    }
                }
            });
            ui.add_enabled_ui(active, |ui| {
                if button(ui, "拔出", false, 60.) {
                    if let Err(e) = self.change(None) {
                        self.message(e.to_string(), true)
                    }
                }
            });
        });
        if i == 0 && button(ui, "恢复内置强攻卡", false, ui.available_width()) {
            if let Err(e) = self.change(Some(Card::builtin())) {
                self.message(e.to_string(), true)
            }
        }
        ui.add_space(5.);
        ui.label(label(
            "仅导入本地 JSON 文件。每个插槽独立保留上一张卡。",
            14.,
            NOTE,
        ));
    }
    fn controls(&mut self, ui: &mut Ui) {
        let card = self.slots[self.selected].active.clone();
        let busy = self.rx.is_some();
        let w = ui.available_width();
        let r = Rect::from_min_size(ui.cursor().min, vec2(w, 164.));
        banner(ui, r, &self.art, self.motion);
        Frame::new().inner_margin(17).show(ui, |ui| {
            ui.set_min_height(129.);
            ui.set_width(w * 0.59);
            let Some(c) = card.as_ref() else {
                ui.label(label(
                    format!("{}插槽为空", NAMES[self.selected]),
                    21.,
                    TEXT,
                ));
                ui.label(label(
                    "选择「插入卡片」加载同档位的策略。内附综合与经济参考卡，暂未做专项实战调优。",
                    15.,
                    NOTE,
                ));
                return;
            };
            let p = &c.strategy.params;
            let scope = if c.rules.is_empty() {
                "固定策略".to_owned()
            } else {
                format!("{} 条分支", c.rules.len())
            };
            ui.add(Label::new(label(&c.name, 24., TEXT).strong()).truncate())
                .on_hover_text(&c.name);
            ui.add(Label::new(label(scope, 14., PEACH)).truncate())
                .on_hover_text(format!("{}    /    SHA-256  {}", c.strategy.id, c.digest()));
            ui.separator();
            ui.columns(3, |ui| {
                for (col, (name, v)) in ui.iter_mut().zip([
                    ("整场权重", format!("{:.0}%", 100. * p.match_weight)),
                    ("上限保护线", format!("{}°", p.carry_floor)),
                    ("冷静", String::from("仅救急")),
                ]) {
                    col.label(label(name, 14., NOTE));
                    col.label(label(v, 19., TEAL));
                }
            });
        });
        ui.add_space(4.);
        panel().show(ui, |ui| {
            ui.set_width(ui.available_width());

            ui.horizontal(|ui| {
                ui.label(label("自动对战", 19., TEXT).strong());
                if self.probe["ready"] == true && !busy {
                    ui.label(label(
                        format!(
                            "{} · 第 {} 场",
                            runner::stage(&self.probe["level"]),
                            self.probe["next_round"]
                        ),
                        15.,
                        TEAL,
                    ));
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    ui.add_enabled_ui(!busy, |ui| {
                        ComboBox::from_id_salt("battle-goal")
                            .width(208.)
                            .selected_text(self.goal.title())
                            .show_ui(ui, |ui| {
                                for goal in Goal::ALL {
                                    if goal.available(&self.probe)
                                        && ui
                                            .selectable_value(&mut self.goal, goal, goal.title())
                                            .changed()
                                    {
                                        self.confirm = false;
                                        self.count = 1;
                                    }
                                }
                            });
                    });
                    ui.label(label("决策目标", 14., NOTE));
                });
            });
            let looping = self.goal.can_repeat(&self.probe);
            ui.add_enabled_ui(
                !busy && card.is_some() && self.goal != Goal::Fragment,
                |ui| {
                    ui.horizontal(|ui| {
                        for (v, t) in [
                            (1, "单场"),
                            (5, "5 场"),
                            (10, "10 场"),
                            (30, "30 场"),
                            (0, "持续循环"),
                        ] {
                            if ui
                                .add_enabled_ui(v == 1 || looping, |ui| {
                                    button(ui, t, self.count == v, if v == 0 { 105. } else { 67. })
                                })
                                .inner
                            {
                                self.count = v;
                            }
                        }
                    });
                    ui.horizontal(|ui| {
                        ui.label(label("每场换规则预算", 15., NOTE));
                        let max = card.as_ref().map_or(0, |c| c.budget_limit);
                        self.budget = self.budget.min(max);
                        ui.add(
                            Slider::new(&mut self.budget, 0..=max)
                                .step_by(10.)
                                .suffix(" 枚"),
                        );
                    });
                },
            );
            ui.label(label(
                self.goal.hint(&self.probe),
                14.,
                if self.goal == Goal::Standard {
                    NOTE
                } else {
                    PEACH
                },
            ));
        });
        ui.add_space(3.);
        let running = busy && self.batch.is_some();
        ui.horizontal(|ui| {
            if running {
                if let Some(dir) = &self.batch {
                    let p = read(dir.join("progress.json"));
                    if let Some(t) = p["turn"].as_u64() {
                        ui.label(label(
                            format!(
                                "第 {t} 回合   {}",
                                p["message"].as_str().unwrap_or_default()
                            ),
                            15.,
                            TEAL,
                        ));
                    }
                }
            } else {
                ui.add_enabled_ui(!busy, |ui| {
                    if button(ui, "检测游戏", false, 122.) {
                        self.probe()
                    }
                });
                ui.add_enabled_ui(
                    !busy && self.goal.can_play(&self.probe) && card.is_some(),
                    |ui| {
                        if button(
                            ui,
                            if self.goal == Goal::Fragment {
                                "仅显示剧情指引"
                            } else {
                                "开始对战"
                            },
                            true,
                            148.,
                        ) {
                            self.confirm = true
                        }
                    },
                );
                if self.probe["ready"] == true {
                    ui.label(label(
                        format!(
                            "备用蜡烛 {}   硬币 {}",
                            self.probe["lives"], self.probe["coins"]
                        ),
                        14.,
                        NOTE,
                    ));
                }
            }
        });
        if self.goal != Goal::Fragment || self.error || busy {
            ui.label(label(
                &self.status,
                15.,
                if self.error { PEACH } else { NOTE },
            ));
        }
        ui.add_space(8.);
        panel().inner_margin(15).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.vertical(|ui| {
                    ui.label(label("本机对战数据", 15., TEXT));
                    let wins: usize = self.records.iter().map(|r| r.2).sum();
                    let total: usize = self.records.iter().map(|r| r.3).sum();
                    ui.label(label(
                        format!(
                            "{} 批次    ·    {} 场已结算    ·    {} 胜",
                            self.records.len(),
                            total,
                            wins
                        ),
                        14.,
                        NOTE,
                    ));
                });
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if button(ui, "打开记录目录", false, 128.) {
                        open(&self.root.join("runs"))
                    }
                });
            });
        });
    }
    fn history(&mut self, ui: &mut Ui) {
        let (r, _) = ui.allocate_exact_size(vec2(ui.available_width(), 142.), Sense::hover());
        banner(ui, r, &self.art, self.motion);
        ui.painter().text(
            r.min + vec2(24., 26.),
            Align2::LEFT_TOP,
            "对战记录",
            FontId::proportional(26.),
            TEXT,
        );
        ui.painter().text(
            r.min + vec2(24., 83.),
            Align2::LEFT_TOP,
            format!("本机归档   /   {} 个批次", self.records.len()),
            FontId::proportional(16.),
            PEACH,
        );
        ui.horizontal(|ui| {
            if button(ui, "打开记录目录", false, 148.) {
                open(&self.root.join("runs"))
            }
            if button(ui, "打开数据目录", false, 130.) {
                open(&self.root)
            }
            if button(ui, "刷新", false, 78.) {
                self.records = count(&self.root);
            }
        });
        if self.records.is_empty() {
            ui.add_space(55.);
            ui.centered_and_justified(|ui| ui.label(label("尚无对战记录", 21., NOTE)));
            return;
        }
        for (dir, r, w, n) in &self.records {
            panel().show(ui, |ui| {
                ui.set_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.label(label(r["name"].as_str().unwrap_or_default(), 18., TEXT));
                    ui.label(label(
                        format!(
                            "{} · 第 {} 场起   ·   {w} 胜 / {n} 场",
                            runner::stage(&r["level"]),
                            r["first"]
                        ),
                        16.,
                        TEAL,
                    ));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if button(ui, "打开批次", false, 102.) {
                            open(dir)
                        }
                    });
                });
                let end = read(dir.join("end.json"));
                let goal = serde_json::from_value::<Goal>(r["goal"].clone()).unwrap_or_default();
                ui.label(label(
                    format!(
                        "{}    {}    {}",
                        r["created"]
                            .as_str()
                            .unwrap_or_default()
                            .chars()
                            .take(19)
                            .collect::<String>()
                            .replace('T', " "),
                        goal.title(),
                        end["message"].as_str().unwrap_or("执行中或上次意外退出")
                    ),
                    14.,
                    NOTE,
                ));
            });
        }
    }
}

impl eframe::App for Desk {
    fn raw_input_hook(&mut self, _: &Context, raw: &mut RawInput) {
        if self.preview.is_some() {
            raw.events
                .retain(|e| matches!(e, eg::Event::Screenshot { .. }));
        }
    }
    fn clear_color(&self, _: &Visuals) -> [f32; 4] {
        [0.0; 4]
    }

    fn update(&mut self, ctx: &Context, _frame: &mut eframe::Frame) {
        if let Some(request) = self.challenge.take() {
            if !ctx.input(|i| i.viewport().close_requested()) {
                if let Err(e) = self.begin_challenge(request) {
                    self.message(e.to_string(), true);
                }
            }
        }
        // Let the waiting user's Stop click win over a simultaneous ready reply.
        if self.cancel_wait.is_none() {
            self.tick(ctx);
        }
        self.panel.tick(ctx, &self.root, self.closing);
        if observe_manually(
            self.preview.is_some(),
            self.batch.is_some(),
            self.closing || ctx.input(|i| i.viewport().close_requested()),
        ) {
            self.observer
                .get_or_insert_with(|| Watch::start(&self.root, ctx));
            ctx.request_repaint_after(Duration::from_millis(450));
        } else {
            self.observer = None;
        }
        CentralPanel::default()
            .frame(
                Frame::new()
                    .fill(BG)
                    .inner_margin(Margin::symmetric(24, 16)),
            )
            .show(ctx, |ui| {
                ground(ui, &self.art, &self.glass);
                let compact = ui.available_width() < 945.;
                ui.horizontal(|ui| {
                    crest(ui);
                    ui.label(label("PUKEY", 25., TEXT).strong().monospace());
                    if !compact {
                        ui.label(label("对战助手", 18., PEACH));
                    }
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if button(ui, "关于", self.about, 62.) {
                            self.about = !self.about;
                            self.appearance = false;
                        }
                        if button(ui, "HUD 与外观", self.appearance, 117.) {
                            self.appearance = !self.appearance;
                            self.about = false;
                        }
                        if button(ui, "对战记录", self.history, 106.) {
                            self.native = false;
                            self.history = true;
                            self.records = count(&self.root)
                        }
                        if button(ui, "控制台", !self.history && !self.native, 90.) {
                            self.native = false;
                            self.history = false
                        }
                        if button(ui, "决策面板", self.native, 110.) {
                            self.native = true;
                            self.history = false;
                        }
                        if self.cancel_wait.is_some() {
                            if button(ui, "停止等待", true, 110.) {
                                self.stop();
                            }
                        } else if self.batch.is_some() {
                            if button(ui, "停止对战", true, 110.) {
                                self.stop();
                            }
                        } else {
                            let text = if self.native || self.challenge_dir.is_some() {
                                "恢复驾驶"
                            } else {
                                "恢复挑战驾驶"
                            };
                            if ui
                                .add_enabled_ui(self.rx.is_none() && !self.closing, |ui| {
                                    button(ui, text, true, 142.)
                                })
                                .inner
                            {
                                if let Err(e) = self.resume_challenge() {
                                    self.message(e.to_string(), true);
                                }
                            }
                        }
                    });
                });
                below_header(ui, self.cancel_wait.as_ref().map(|_| self.status.as_str()));
                if !self.native {
                    if let Some(observer) = &self.observer {
                        advice_strip(ui, observer.shared.view());
                    }
                }
                if let Some(error) = self.panel.error() {
                    ui.label(label(error, 14., PEACH));
                }
                ScrollArea::vertical().show(ui, |ui| {
                    if self.native {
                        self.decision_view(ui);
                        return;
                    }
                    if self.challenge_dir.is_some() && !self.history {
                        self.challenge_controls(ui);
                    }
                    if self.history {
                        self.history(ui)
                    } else if self.challenge_dir.is_none() {
                        ui.horizontal_top(|ui| {
                            let width = ui.available_width();
                            ui.allocate_ui_with_layout(
                                vec2(265., 0.),
                                Layout::top_down(Align::Min),
                                |ui| {
                                    ui.add_enabled_ui(self.rx.is_none(), |ui| self.rack(ui));
                                },
                            );
                            ui.add_space(12.);
                            ui.allocate_ui_with_layout(
                                vec2(width - 300., 0.),
                                Layout::top_down(Align::Min),
                                |ui| self.controls(ui),
                            );
                        });
                    }
                });
            });
        if self.cancel_wait.is_some() {
            if ctx.input(|i| i.viewport().close_requested() || !i.pointer.any_down()) {
                self.tick(ctx);
            } else {
                ctx.request_repaint_after(Duration::from_millis(120));
            }
        }
        self.appearance_window(ctx);
        self.about_window(ctx);
        if self.hud_enabled {
            if let Some(hud) = &mut self.hud {
                hud.set_opacity(self.opacity);
                hud.set_motion(self.motion);
                hud.show(ctx, self.stop || self.closing);
            } else if let Some(observer) = &self.observer {
                crate::hud::show_manual(ctx, &observer.shared, self.opacity, self.motion);
            }
        }
        if self.confirm {
            eg::Modal::new(Id::new("start")).show(ctx, |ui| {
                ui.set_width(385.);
                ui.label(label("确认开始自动对战", 20., TEXT));
                let qty = if self.count == 0 {
                    "持续至停止".into()
                } else {
                    format!("最多 {} 场", self.count)
                };
                ui.label(format!(
                    "{} · 第 {} 场起，{}，{}，{}。每场最多花费 {} 枚游戏硬币换规则。",
                    runner::stage(&self.probe["level"]),
                    self.probe["next_round"],
                    NAMES[self.selected],
                    self.goal.title(),
                    qty,
                    self.budget
                ));
                ui.label(label(
                    "自动操作会推进游戏存档，失败可能消耗生命。可随时在控制台停止。",
                    15.,
                    PEACH,
                ));
                ui.horizontal(|ui| {
                    if button(ui, "取消", false, 100.) {
                        self.confirm = false
                    }
                    if button(ui, "确认开始", true, 125.) {
                        self.confirm = false;
                        if let Err(e) = self.start() {
                            self.message(e.to_string(), true)
                        }
                    }
                });
            });
        }
        if let Some(path) = &self.preview {
            self.frames += 1;
            ctx.request_repaint();
            if self.frames == 12 {
                ctx.send_viewport_cmd(ViewportCommand::Screenshot(Default::default()))
            }
            let saved = ctx.input(|input| {
                for evt in &input.events {
                    if let eg::Event::Screenshot { image, .. } = evt {
                        let mut enc = png::Encoder::new(
                            fs::File::create(path).unwrap(),
                            image.width() as u32,
                            image.height() as u32,
                        );
                        enc.set_color(png::ColorType::Rgba);
                        enc.set_depth(png::BitDepth::Eight);
                        enc.write_header()
                            .unwrap()
                            .write_image_data(
                                &image
                                    .pixels
                                    .iter()
                                    .flat_map(|c| c.to_array())
                                    .collect::<Vec<_>>(),
                            )
                            .unwrap();
                        return true;
                    }
                }
                false
            });
            if saved || self.frames > 100 {
                ctx.send_viewport_cmd(ViewportCommand::Close)
            }
        }
    }
}
pub fn launch(
    root: PathBuf,
    preview: Option<PathBuf>,
    challenge: Option<runner::Challenge>,
    open_panel: bool,
) -> Res<()> {
    let icon = eframe::icon_data::from_png_bytes(include_bytes!("../assets/pukey.png"))?;
    let opts = eframe::NativeOptions {
        viewport: ViewportBuilder::default()
            .with_active(challenge.is_none() && preview.is_none())
            .with_inner_size([1030., 720.])
            .with_min_inner_size([910., 630.])
            .with_icon(icon.clone()),
        ..Default::default()
    };
    eframe::run_native(
        "PUKEY Desk   ·   对战助手",
        opts,
        Box::new(move |cc| {
            Ok(Box::new(Desk::new(
                cc, root, preview, challenge, open_panel,
            )))
        }),
    )
    .map_err(|e| e.to_string().into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn observer_only_runs_outside_preview_driving_and_shutdown() {
        for preview in [true, false] {
            for driving in [true, false] {
                for closing in [true, false] {
                    assert_eq!(
                        observe_manually(preview, driving, closing),
                        (preview, driving, closing) == (false, false, false)
                    );
                }
            }
        }
    }

    #[test]
    fn console_displays_manual_advice_without_a_command() {
        let ctx = Context::default();
        let event = Observation::Live(std::sync::Arc::new(crate::watch::Advice {
            pid: 7,
            frame: json!({"decision":{"title":"manual"}}),
            hud: json!({"message":"manual","turn":4,"round":9}),
        }));
        let out = ctx.run(RawInput::default(), |ctx| {
            CentralPanel::default().show(ctx, |ui| advice_strip(ui, event.clone()));
        });
        assert!(out
            .shapes
            .iter()
            .any(|s| matches!(&s.shape,Shape::Text(t) if t.galley.text()=="manual")));
        assert!(out.platform_output.commands.is_empty());
    }

    #[test]
    fn live_wait_reason_is_below_header_even_when_wrapped() {
        for width in [910., 1030.] {
            let ctx = Context::default();
            let input = RawInput {
                screen_rect: Some(Rect::from_min_size(Pos2::ZERO, vec2(width, 630.))),
                ..Default::default()
            };
            let _ = ctx.run(input, |ctx| {
                CentralPanel::default()
                    .frame(Frame::new().inner_margin(Margin::symmetric(24, 16)))
                    .show(ctx, |ui| {
                        ui.horizontal(|ui| crest(ui));
                        let reason = "等待报价及游戏焦点稳定。".repeat(18);
                        let area = below_header(ui, Some(&reason)).unwrap();
                        assert!(area.top() >= 86.);
                        assert!(area.right() <= width - 23.);
                        assert!(area.bottom() <= ui.cursor().top());
                    });
            });
        }
    }
}
