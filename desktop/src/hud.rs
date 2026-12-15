//! A separate, non-activating viewport. Never consult the game for decision data.
use eframe::egui::*;
use serde_json::Value;
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};
use windows_sys::Win32::{Foundation::RECT, UI::WindowsAndMessaging::*};

const INK: Color32 = Color32::from_rgb(20, 10, 23);
const IVORY: Color32 = Color32::from_rgb(255, 248, 232);
const ROSE: Color32 = Color32::from_rgb(255, 72, 137);
const BLUSH: Color32 = Color32::from_rgb(255, 163, 198);
const TEAL: Color32 = Color32::from_rgb(124, 246, 224);
const GOLD: Color32 = Color32::from_rgb(255, 207, 123);
const CORAL: Color32 = Color32::from_rgb(255, 142, 130);
const MUTED: Color32 = Color32::from_rgb(229, 206, 223);
const DEFAULT_OPACITY: u8 = 88;
const WIDTH: f32 = 378.;
const HEIGHT: f32 = 197.;
const MAX_AGE: Duration = Duration::from_secs(12);

#[derive(Clone)]
pub struct ChallengeHud {
    pid: u32,
    file: PathBuf,
    started: SystemTime,
    opacity: u8,
    motion: bool,
}

fn position(pid: u32, scale: f32, manual: bool) -> Option<Pos2> {
    // Use the verified Chinese game window only if it belongs to this challenge.
    let mut rect = RECT::default();
    let mut owner = 0;
    unsafe {
        let hwnd = FindWindowW(
            windows_sys::w!("UnrealWindow"),
            windows_sys::w!("酒鬼女神的酒诡"),
        );
        if hwnd.is_null()
            || GetWindowThreadProcessId(hwnd, &mut owner) == 0
            || owner != pid
            || IsIconic(hwnd) != 0
            || (manual && IsWindowVisible(hwnd) == 0)
            || GetWindowRect(hwnd, &mut rect) == 0
        {
            if manual {
                return None;
            }
            rect = RECT::default();
            rect.right = GetSystemMetrics(SM_CXSCREEN);
        }
    }
    Some(pos2(
        (rect.right as f32 / scale - WIDTH - 22.).max(rect.left as f32 / scale),
        rect.top as f32 / scale + 31.,
    ))
}

fn builder(at: Pos2) -> ViewportBuilder {
    ViewportBuilder::default()
        .with_title("PUKEY · 挑战 HUD")
        .with_position(at)
        .with_inner_size([WIDTH, HEIGHT])
        .with_active(false)
        .with_decorations(false)
        .with_resizable(false)
        .with_transparent(true)
        .with_mouse_passthrough(true)
        .with_taskbar(false)
        .with_always_on_top()
}

fn amount(v: &Value) -> String {
    v.as_i64()
        .map(|n| n.to_string())
        .unwrap_or_else(|| "—".into())
}

fn probability(v: &Value) -> String {
    v.as_f64()
        .filter(|n| (0.0..=1.0).contains(n))
        .map(|n| format!("{:.1}%", n * 100.))
        .unwrap_or_else(|| "—".into())
}

fn drinks(v: &Value) -> String {
    v.as_array()
        .filter(|a| a.len() == 3 && a.iter().all(Value::is_i64))
        .map(|a| a.iter().map(amount).collect::<Vec<_>>().join("  ·  "))
        .unwrap_or_else(|| "—".into())
}

impl ChallengeHud {
    pub fn new(pid: u32, root: &Path) -> Self {
        Self {
            pid,
            file: root.join("progress.json"),
            started: SystemTime::now(),
            opacity: DEFAULT_OPACITY,
            motion: true,
        }
    }

    pub fn set_opacity(&mut self, percent: u8) {
        self.opacity = percent.clamp(30, 100);
    }

    pub fn set_motion(&mut self, enabled: bool) {
        self.motion = enabled;
    }

    fn fresh(&self) -> Option<Value> {
        let file = fs::File::open(&self.file).ok()?;
        let modified = file.metadata().ok()?.modified().ok()?;
        if modified < self.started || modified.elapsed().ok()? > MAX_AGE {
            return None;
        }
        let mut bytes = Vec::new();
        file.take(65536).read_to_end(&mut bytes).ok()?;
        serde_json::from_slice(&bytes).ok()
    }

    pub fn read(&self) -> Value {
        self.fresh()
            .unwrap_or_else(|| serde_json::json!({"message":"等待引擎更新…"}))
    }

    pub fn show(&self, ctx: &Context, stopping: bool) {
        let hud = self.clone();
        ctx.show_viewport_deferred(
            ViewportId::from_hash_of("pukey-challenge-hud"),
            builder(position(self.pid, ctx.pixels_per_point(), false).unwrap()),
            move |ctx, class| {
                if class == ViewportClass::Embedded {
                    return;
                }
                ctx.request_repaint_after(Duration::from_millis(120));
                let p = if stopping || hud.file.with_file_name("STOP").exists() {
                    serde_json::json!({"message":"正在停止，等待记录写入…"})
                } else {
                    hud.read()
                };
                CentralPanel::default().frame(Frame::NONE).show(ctx, |ui| {
                    let rect = ui.available_rect_before_wrap();
                    let t = if hud.motion {
                        ctx.input(|i| i.time)
                    } else {
                        0.
                    };
                    render(ui.painter(), rect, &p, hud.opacity, t, false);
                });
            },
        );
    }
}

pub fn show_manual(ctx: &Context, shared: &crate::watch::Shared, opacity: u8, motion: bool) {
    use crate::watch::{View, HUD_ID};
    let View::Live(current) = shared.view() else {
        return;
    };
    let Some(at) = position(current.pid, ctx.pixels_per_point(), true) else {
        return;
    };
    let feed = shared.clone();
    ctx.show_viewport_deferred(
        ViewportId::from_hash_of(HUD_ID),
        builder(at).with_title("PUKEY · 实时建议"),
        move |ctx, class| {
            if class == ViewportClass::Embedded {
                return;
            }
            // The HUD can repaint while the desktop's main window is minimized.
            // Recheck the game and latest frame independently of that window.
            ctx.request_repaint_after(Duration::from_millis(150));
            let View::Live(advice) = feed.view() else {
                return;
            };
            let Some(pos) = position(advice.pid, ctx.pixels_per_point(), true) else {
                return;
            };
            if ctx.input(|i| {
                i.viewport()
                    .outer_rect
                    .is_some_and(|r| r.min.distance(pos) > 2.)
            }) {
                ctx.send_viewport_cmd(ViewportCommand::OuterPosition(pos));
            }
            CentralPanel::default().frame(Frame::NONE).show(ctx, |ui| {
                let t = if motion { ctx.input(|i| i.time) } else { 0. };
                render(
                    ui.painter(),
                    ui.available_rect_before_wrap(),
                    &advice.hud,
                    opacity,
                    t,
                    true,
                );
            });
        },
    );
}

fn backing(percent: u8) -> Color32 {
    let alpha = (percent.clamp(30, 100) as u16 * 255 + 50) / 100;
    Color32::from_rgba_unmultiplied(19, 11, 24, alpha as u8)
}

// One line per slot. Text opacity is independent from the translucent backing.
// A dark keyline keeps the numbers legible over the game's bright windows.
fn caption(p: &Painter, at: Pos2, width: f32, text: impl Into<String>, size: f32, color: Color32) {
    let mut job = text::LayoutJob::simple_singleline(
        text.into().replace(['\r', '\n'], " "),
        FontId::proportional(size),
        color,
    );
    job.wrap.max_width = width.max(1.);
    job.wrap.max_rows = 1;
    job.wrap.break_anywhere = true;
    let galley = p.layout_job(job);
    let origin = at - vec2(0., galley.size().y / 2.);
    for offset in [vec2(0., -1.), vec2(-1., 0.), vec2(1., 0.), vec2(0., 1.)] {
        p.galley_with_override_text_color(origin + offset, galley.clone(), INK);
    }
    p.galley(origin, galley, color);
}

fn phase_name(p: &Value) -> &str {
    match p["phase"].as_str() {
        Some("play") => "出牌",
        Some("pick") => "选杯",
        Some("rules") => "换规则",
        Some("offer") => "酒单",
        Some("discard") => "弃牌",
        Some("target") => "指定目标",
        Some("lobby") => "酒吧",
        Some("settlement") => "结算",
        Some(other) => other,
        None if p["turn"].as_i64() == Some(0) => "酒吧",
        None => "等待",
    }
}

fn render(p: &Painter, bounds: Rect, data: &Value, opacity: u8, time: f64, manual: bool) {
    let compact = !data["player"].is_number() && !data["opponent"].is_number();
    let h = if compact { 86. } else { HEIGHT };
    let o = bounds.min;
    let at = |x: f32, y: f32| o + vec2(x, y);
    let outline = [
        (1., 10.),
        (10., 1.),
        (WIDTH - 10., 1.),
        (WIDTH - 1., 10.),
        (WIDTH - 1., h - 10.),
        (WIDTH - 10., h - 1.),
        (10., h - 1.),
        (1., h - 10.),
    ];
    let edge = Color32::from_rgb(163, 97, 125);
    p.add(Shape::convex_polygon(
        outline.iter().map(|&(x, y)| at(x, y)).collect(),
        backing(opacity),
        Stroke::new(1., edge),
    ));

    // Dry-brush cuts and a four-point glint echo the tavern's painted signs.
    p.add(Shape::convex_polygon(
        vec![at(8., 10.), at(108., 9.), at(98., 33.), at(7., 35.)],
        ROSE,
        Stroke::NONE,
    ));
    for (x, y, end) in [
        (61., 10., 114.),
        (86., 16., 109.),
        (91., 28., 104.),
        (21., 35., 81.),
    ] {
        p.line_segment([at(x, y), at(end, y - 1.)], Stroke::new(1.5, ROSE));
    }
    let pulse = if (compact && !data["round"].is_number()) || p.ctx().style().animation_time <= 0. {
        0.
    } else {
        (time as f32 * 2.4).sin()
    };
    let center = at(23., 22.);
    let rays = [
        vec2(0., -9. - pulse),
        vec2(7., 0.),
        vec2(0., 9. + pulse),
        vec2(-7., 0.),
    ];
    for i in 0..4 {
        p.add(Shape::convex_polygon(
            vec![
                center,
                center + rays[i],
                center + (rays[i] + rays[(i + 1) % 4]) * 0.27,
            ],
            INK,
            Stroke::NONE,
        ));
    }
    p.text(
        at(35., 22.),
        Align2::LEFT_CENTER,
        if manual { "手动建议" } else { "PUKEY" },
        FontId::proportional(15.),
        INK,
    );
    let round = amount(&data["round"]);
    let context = match (data["round"].is_number(), data["turn"].as_i64()) {
        (true, Some(turn)) if turn > 0 => format!("第 {round} 场    第 {turn} 回合"),
        (true, _) => format!("第 {round} 场"),
        _ => "挑战模式".to_owned(),
    };
    caption(p, at(119., 22.), 164., context, 15., IVORY);
    caption(p, at(292., 22.), 74., phase_name(data), 15., BLUSH);
    p.line_segment([at(280., 15.), at(277., 29.)], Stroke::new(1., edge));
    let message = match data["message"].as_str() {
        Some("settlement") => "本场结算中",
        Some("waiting_for_input") => "等待操作就绪…",
        Some("stopped") => "驾驶已停止",
        Some(s) if !s.trim().is_empty() => s,
        _ => "等待引擎更新…",
    };
    let title_size = match message.chars().count() {
        0..=15 => 22.,
        16..=19 => 18.,
        _ => 16.,
    };
    caption(p, at(16., 56.), 347., message, title_size, IVORY);
    let rule = |y| p.line_segment([at(16., y), at(WIDTH - 16., y)], Stroke::new(1., edge));
    rule(76.);
    p.line_segment([at(16., 76.), at(76., 76.)], Stroke::new(2., ROSE));
    if compact {
        return;
    }
    for (x, label, key, max_key, c) in [
        (16., "我方", "player", "player_max", TEAL),
        (196., "梵", "opponent", "opponent_max", GOLD),
    ] {
        let score = format!("{} / {}°", amount(&data[key]), amount(&data[max_key]));
        caption(p, at(x, 94.), 36., label, 15., c);
        caption(p, at(x + 42., 94.), 124., score, 17., c);
        let bar = Rect::from_min_size(at(x, 109.), vec2(166., 5.));
        p.rect_filled(bar, 1., INK);
        if let (Some(n), Some(cap)) = (
            data[key].as_f64(),
            data[max_key].as_f64().filter(|m| *m > 0.),
        ) {
            let w = bar.width() * (n / cap).clamp(0., 1.) as f32;
            if w > 0. {
                p.rect_filled(Rect::from_min_size(bar.min, vec2(w, 5.)), 1., c);
            }
        }
    }
    caption(
        p,
        at(16., 135.),
        175.,
        format!("酒单   {}", drinks(&data["drinks"])),
        15.,
        IVORY,
    );
    caption(
        p,
        at(196., 135.),
        79.,
        format!("生命  {}", amount(&data["lives"])),
        15.,
        MUTED,
    );
    caption(
        p,
        at(278., 135.),
        89.,
        format!("硬币  {}", amount(&data["coins"])),
        15.,
        GOLD,
    );
    rule(153.);
    caption(p, at(16., 174.), 73., "本回合", 15., MUTED);
    caption(
        p,
        at(101., 174.),
        123.,
        format!("胜  {}", probability(&data["win"])),
        17.,
        TEAL,
    );
    caption(
        p,
        at(238., 174.),
        125.,
        format!("负  {}", probability(&data["loss"])),
        17.,
        CORAL,
    );
}

/// A local illustration, using the same renderer and opacity as the live overlay.
pub fn preview(ui: &mut Ui, percent: u8) {
    let sample = serde_json::json!({
        "phase":"play", "message":"使用查验 · 左杯", "turn":5, "round":8,
        "player":16, "player_max":26, "opponent":12, "opponent_max":19,
        "drinks":[1,5,5], "lives":0, "coins":937, "win":0.76667, "loss":0.0
    });
    let (rect, _) = ui.allocate_exact_size(vec2(WIDTH, HEIGHT), Sense::hover());
    render(ui.painter(), rect, &sample, percent, 0., false);
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn opacity_changes_the_plate_not_the_ink() {
        let mut hud = ChallengeHud::new(0, Path::new("."));
        assert!(hud.motion);
        hud.set_motion(false);
        assert!(!hud.motion);
        assert_eq!(hud.opacity, 88);
        assert_eq!(backing(hud.opacity).a(), 224);
        hud.set_opacity(0);
        assert_eq!(hud.opacity, 30);
        assert_eq!(backing(hud.opacity).a(), 77);
        hud.set_opacity(255);
        assert_eq!(hud.opacity, 100);
        assert_eq!(backing(hud.opacity).a(), 255);
        for c in [INK, IVORY, ROSE, BLUSH, TEAL, GOLD, CORAL, MUTED] {
            assert_eq!(c.a(), 255);
        }
        for value in [30, 88, 100] {
            let ctx = Context::default();
            let output = ctx.run(RawInput::default(), |ctx| {
                CentralPanel::default().frame(Frame::NONE).show(ctx, |ui| {
                    preview(ui, value);
                });
            });
            assert!(output
                .shapes
                .iter()
                .any(|s| { matches!(&s.shape, Shape::Path(path) if path.fill == backing(value)) }));
            assert!(output.shapes.iter().any(|s| {
                matches!(&s.shape, Shape::Text(t) if t.galley.text().contains("76.7%") && t.fallback_color == TEAL)
            }));
        }
    }

    #[test]
    fn all_text_stays_in_bounds_and_no_stale_chance_in_lobby() {
        let ctx = Context::default();
        let bounds = Rect::from_min_size(Pos2::ZERO, vec2(WIDTH, HEIGHT));
        for compact in [false, true] {
            let mut data = json!({
                "round":99, "turn":0, "message":"Long wrapped action\n".repeat(12)
            });
            if !compact {
                data = json!({
                    "round":99, "turn":123, "phase":"target", "message":"X".repeat(90),
                    "player":123, "player_max":999, "opponent":640, "opponent_max":650,
                    "drinks":[-243,999,123], "coins":999,"lives":1,"win":0.0,"loss":1.0
                });
            }
            let output = ctx.run(
                RawInput {
                    screen_rect: Some(bounds),
                    ..Default::default()
                },
                |ctx| {
                    CentralPanel::default().frame(Frame::NONE).show(ctx, |ui| {
                        render(ui.painter(), bounds, &data, 30, 0., false);
                    });
                },
            );
            let mut loss = false;
            let mut elided = false;
            for shape in output.shapes {
                if let Shape::Text(t) = shape.shape {
                    let text_bounds = Rect::from_min_size(t.pos, t.galley.size());
                    assert!(bounds.contains_rect(text_bounds), "{text_bounds:?}");
                    assert_eq!(t.galley.rows.len(), 1);
                    if compact {
                        assert!(text_bounds.bottom() < 86.);
                    }
                    loss |= t.galley.text().contains("100.0%");
                    elided |= t.galley.elided;
                }
            }
            assert!(elided);
            assert_eq!(loss, !compact);
        }
    }

    #[test]
    fn manual_hud_renders_only_the_supplied_message() {
        let ctx = Context::default();
        let bounds = Rect::from_min_size(Pos2::ZERO, vec2(WIDTH, HEIGHT));
        let data = json!({"message":"fresh advice", "turn": 2, "round":7});
        let output = ctx.run(
            RawInput {
                screen_rect: Some(bounds),
                ..Default::default()
            },
            |ctx| {
                CentralPanel::default().frame(Frame::NONE).show(ctx, |ui| {
                    render(ui.painter(), bounds, &data, 88, 0., true);
                });
            },
        );
        let text = output
            .shapes
            .iter()
            .filter_map(|s| match &s.shape {
                Shape::Text(t) => Some(t.galley.text()),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert!(text.contains(&"手动建议"));
        assert!(text.contains(&"fresh advice"));
        assert!(!text.contains(&"PUKEY"));
    }

    #[test]
    fn passive_window_and_optional_fields() {
        let v = builder(pos2(10., 20.));
        assert_eq!(v.active, Some(false));
        assert_eq!(v.decorations, Some(false));
        assert_eq!(v.transparent, Some(true));
        assert_eq!(v.mouse_passthrough, Some(true));
        assert_eq!(v.window_level, Some(WindowLevel::AlwaysOnTop));
        assert_eq!(drinks(&json!([-3, 5, 9])), "-3  ·  5  ·  9");
        assert_eq!(drinks(&json!([null, 5, 9])), "—");
        assert_eq!(probability(&json!(0)), "0.0%");
        assert_eq!(probability(&json!(0.125)), "12.5%");
        assert_eq!(probability(&json!(1.5)), "—");
        assert_eq!(probability(&Value::Null), "—");
    }
    #[test]
    fn startup_does_not_revive_a_previous_worker() {
        let root = std::env::temp_dir().join(format!("hud-test-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let path = root.join("progress.json");
        fs::write(&path, br#"{"message":"before","round":5}"#).unwrap();
        let mut hud = ChallengeHud::new(1, &root);
        hud.started = fs::metadata(&path).unwrap().modified().unwrap() + Duration::from_secs(1);
        assert_eq!(hud.read()["round"], Value::Null);
        hud.started = SystemTime::UNIX_EPOCH;
        assert_eq!(hud.read()["round"], 5);
        fs::write(&path, "{").unwrap();
        assert_eq!(hud.read()["round"], Value::Null);
        fs::remove_file(path).unwrap();
        fs::remove_dir(root).unwrap();
    }
}
