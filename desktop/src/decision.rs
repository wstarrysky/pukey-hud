//! Read-only decision graph. Switching branches never changes the driver's plan.
use eframe::egui::*;
use serde_json::Value;
use std::{
    fs,
    path::Path,
    time::{Duration, Instant, SystemTime},
};

use crate::tavern::{
    banner, diamond, BORDER as EDGES, NOTE, PEACH as GOLD, ROSE, TEAL as MINT, TEXT,
};
const BLUE: Color32 = Color32::from_rgb(182, 165, 234);
const RED: Color32 = Color32::from_rgb(255, 133, 115);
const OUTCOMES: [(&str, &str, Color32); 4] = [
    ("win", "胜", MINT),
    ("loss", "负", RED),
    ("draw", "平", GOLD),
    ("ongoing", "继续", BLUE),
];

#[derive(Default)]
pub struct Graph {
    frame: Value,
    observer: Option<std::sync::Arc<crate::watch::Advice>>,
    selected: usize,
    read_at: Option<Instant>,
    started: Option<SystemTime>,
    updated: Option<SystemTime>,
}

fn list(v: &Value) -> &[Value] {
    v.as_array().map(Vec::as_slice).unwrap_or_default()
}
fn num(v: &Value) -> String {
    v.as_f64()
        .filter(|x| x.is_finite())
        .map(|n| {
            if n.fract() == 0. {
                format!("{n:.0}")
            } else {
                format!("{n:.1}")
            }
        })
        .unwrap_or_else(|| "—".into())
}
fn pct(v: &Value) -> String {
    v.as_f64()
        .filter(|n| (0.0..=1.0).contains(n))
        .map(|n| num(&Value::from((n * 1000.).round() / 10.)) + "%")
        .unwrap_or_else(|| "—".into())
}
fn join(v: &Value) -> String {
    let items = list(v);
    if items.is_empty() {
        "—".into()
    } else {
        items.iter().map(num).collect::<Vec<_>>().join("  ·  ")
    }
}
fn box_at(ui: &mut Ui, rect: Rect, selected: bool, render: impl FnOnce(&mut Ui)) {
    let bg = if selected {
        Color32::from_rgb(80, 25, 53)
    } else {
        Color32::from_rgb(40, 25, 39)
    };
    ui.painter().rect(
        rect,
        5.,
        bg,
        Stroke::new(1., if selected { ROSE } else { EDGES }),
        StrokeKind::Inside,
    );
    if selected {
        p_mark(ui.painter(), rect);
    }
    let mut child = ui.new_child(
        UiBuilder::new()
            .max_rect(rect.shrink2(vec2(12., 8.)))
            .layout(Layout::top_down(Align::Min)),
    );
    child.set_clip_rect(ui.clip_rect().intersect(rect));
    child.spacing_mut().item_spacing.y = 4.;
    render(&mut child);
}
fn p_mark(p: &Painter, r: Rect) {
    p.line_segment(
        [r.left_top() + vec2(1., 4.), r.left_bottom() + vec2(1., -4.)],
        Stroke::new(2., ROSE),
    );
    diamond(p, r.left_center(), 5., GOLD);
}
fn line(ui: &mut Ui, t: impl Into<String>, size: f32, color: Color32) {
    let text = t.into();
    ui.add(Label::new(RichText::new(&text).size(size).color(color)).truncate())
        .on_hover_text(text);
}
fn link(p: &Painter, start: Pos2, end: Pos2, c: Color32) {
    let dx = (end.x - start.x) * 0.55;
    let stroke = Stroke::new(1.5, c);
    let tip = end - vec2(6., 0.);
    p.add(epaint::CubicBezierShape::from_points_stroke(
        [start, start + vec2(dx, 0.), tip - vec2(dx, 0.), tip],
        false,
        Color32::TRANSPARENT,
        stroke,
    ));
    p.add(Shape::convex_polygon(
        vec![end, tip + vec2(0., 3.5), tip - vec2(0., 3.5)],
        c,
        Stroke::NONE,
    ));
}
fn bar(ui: &mut Ui, v: &Value) {
    if !v["win"].is_number() {
        return;
    }
    let (r, _) = ui.allocate_exact_size(vec2(ui.available_width(), 5.), Sense::hover());
    let mut x = r.left();
    for (key, _, c) in OUTCOMES {
        let end =
            (x + r.width() * v[key].as_f64().unwrap_or(0.).clamp(0., 1.) as f32).min(r.right());
        if end > x {
            ui.painter().rect_filled(
                Rect::from_min_max(pos2(x, r.top()), pos2(end, r.bottom())),
                2.,
                c,
            );
        }
        x = end;
    }
}
fn recommended(f: &Value) -> Option<usize> {
    let d = &f["decision"];
    list(&f["options"]).iter().position(|o| {
        d["action"].is_string()
            && ["action", "slot", "slots", "card", "index"]
                .iter()
                .all(|k| d[*k] == o[*k])
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn manual_graph_keeps_the_selection_until_change_and_clears_on_handoff() {
        let mut graph = Graph::default();
        let advice = std::sync::Arc::new(crate::watch::Advice {
            pid: 7,
            frame: json!({"state":{"round":1,"turn":1},"decision":{"title":"manual"},
                         "source":"live","observer":true,"options":[]}),
            hud: json!({"message":"manual"}),
        });
        graph.observe(&advice);
        graph.selected = 2;
        graph.observe(&advice);
        assert_eq!(graph.selected, 2);
        assert_eq!(graph.frame["decision"]["title"], "manual");
        graph.begin();
        assert!(graph.frame.is_null());
        assert!(graph.observer.is_none());
        assert!(graph.started.is_some());
        assert_eq!(graph.selected, 0);
    }
    #[test]
    fn native_view_switches_comparison_without_changing_advice_or_opening_urls() {
        let mut graph = Graph {
            frame: json!({
                "state": {"round": 6, "turn": 2, "drinks":[1,1,5], "known":[null,1,null]},
                "decision": {"action":"pick","slot":0},
                "options": [
                    {"action":"pick","slot":0,"title":"A","win":1.0},
                    {"action":"pick","slot":1,"title":"B","win":0.25,
                     "branches":[{"label":"A","probability":0.5,"next":"B"}]}
                ]
            }),
            ..Graph::default()
        };
        assert_eq!(recommended(&graph.frame), Some(0));
        let ctx = Context::default();
        let pos = pos2(400., 152.);
        for pressed in [None, Some(true), Some(false)] {
            let mut input = RawInput {
                screen_rect: Some(Rect::from_min_size(Pos2::ZERO, vec2(900., 610.))),
                ..Default::default()
            };
            if let Some(pressed) = pressed {
                input.events.push(Event::PointerMoved(pos));
                input.events.push(Event::PointerButton {
                    pos,
                    button: PointerButton::Primary,
                    pressed,
                    modifiers: Modifiers::NONE,
                });
            }
            graph.read_at = Some(Instant::now());
            let output = ctx.run(input, |ctx| {
                CentralPanel::default().show(ctx, |ui| graph.show(ui, Path::new(""), false));
            });
            assert!(!output
                .platform_output
                .commands
                .iter()
                .any(|cmd| matches!(cmd, OutputCommand::OpenUrl(_))));
        }
        assert_eq!(graph.selected, 1);
        assert_eq!(recommended(&graph.frame), Some(0));
        assert_eq!(pct(&json!(0.125)), "12.5%");
        assert_eq!(pct(&Value::Null), "—");
    }
}
impl Graph {
    pub fn begin(&mut self) {
        *self = Self::default();
        self.started = Some(SystemTime::now());
    }
    pub fn observe(&mut self, advice: &std::sync::Arc<crate::watch::Advice>) {
        if self
            .observer
            .as_ref()
            .is_some_and(|prev| std::sync::Arc::ptr_eq(prev, advice))
        {
            return;
        }
        self.observer = Some(advice.clone());
        self.set_frame(advice.frame.clone());
    }
    fn refresh(&mut self, root: &Path) {
        if self.observer.is_some() {
            return;
        }
        if self
            .read_at
            .is_some_and(|t| t.elapsed() < Duration::from_millis(110))
        {
            return;
        }
        self.read_at = Some(Instant::now());
        let path = root.join("decision.json");
        let Ok(meta) = fs::metadata(&path) else {
            return;
        };
        let Ok(time) = meta.modified() else {
            return;
        };
        if Some(time) < self.started || self.updated == Some(time) || meta.len() > 8_388_608 {
            return;
        }
        let Some(frame) = fs::read(path)
            .ok()
            .and_then(|s| serde_json::from_slice::<Value>(&s).ok())
        else {
            return;
        };
        if !frame["state"].is_object()
            || frame.get("cheat").is_some()
            || frame["state"].get("cheat").is_some()
        {
            return;
        }
        self.set_frame(frame);
        self.updated = Some(time);
    }
    fn set_frame(&mut self, frame: Value) {
        let s = &frame["state"];
        let old = &self.frame["state"];
        if ["round", "level", "turn", "phase"]
            .iter()
            .any(|k| s[*k] != old[*k])
            || self.frame["options"] != frame["options"]
        {
            self.selected = recommended(&frame).filter(|&i| i < 5).unwrap_or(0);
        }
        self.frame = frame;
    }
    pub fn hero(
        &mut self,
        ui: &mut Ui,
        root: &Path,
        art: &TextureHandle,
        motion: bool,
        running: bool,
    ) {
        self.refresh(root);
        let progress = if running
            && fs::metadata(root.join("progress.json"))
                .and_then(|m| m.modified())
                .ok()
                >= self.started
        {
            fs::read(root.join("progress.json"))
                .ok()
                .and_then(|bytes| serde_json::from_slice::<Value>(&bytes).ok())
                .unwrap_or_default()
        } else {
            Value::Null
        };
        let pending = running && progress["turn"] == 0;
        let d = &self.frame["decision"];
        let (heading, title, why) = if pending {
            (
                "酒吧准备",
                progress["message"].as_str().unwrap_or("核对站位"),
                "等待入座后刷新下方对局路径",
            )
        } else if self.observer.is_some() {
            (
                "实时建议 · 手动操作",
                d["title"].as_str().unwrap_or("等待可操作局面"),
                d["reason"].as_str().unwrap_or("只读观察，不向游戏发送操作"),
            )
        } else if self.frame["stop"] == "settlement" {
            (
                "本场结算",
                "本场已结束",
                "详细结果与逐回合路径可在完整看板中查看",
            )
        } else {
            (
                "引擎建议",
                d["title"].as_str().unwrap_or("等待下一次决策"),
                d["reason"]
                    .as_str()
                    .unwrap_or("接收公开局面后显示候选行动与推演分支"),
            )
        };
        let (r, _) = ui.allocate_exact_size(vec2(ui.available_width(), 153.), Sense::hover());
        banner(ui, r, art, motion);
        let mut inner = ui.new_child(
            UiBuilder::new()
                .max_rect(Rect::from_min_size(
                    r.min + vec2(21., 14.),
                    vec2(r.width() - 285., 129.),
                ))
                .layout(Layout::top_down(Align::Min)),
        );
        inner.spacing_mut().item_spacing.y = 6.;
        inner.set_clip_rect(ui.clip_rect().intersect(r));
        inner.horizontal(|ui| {
            ui.label(RichText::new(heading).size(15.).strong().color(ROSE));
            if pending {
                ui.label(RichText::new(format!("第 {} 场", num(&progress["round"]))).color(GOLD));
            } else if !running && self.observer.is_none() {
                ui.label(RichText::new("最近一帧").size(13.).color(NOTE));
            }
        });
        line(&mut inner, title, 25., TEXT);
        inner
            .add(Label::new(RichText::new(why).color(NOTE).size(15.)).wrap())
            .on_hover_text(why);
    }
    pub fn show(&mut self, ui: &mut Ui, root: &Path, running: bool) {
        ui.ctx().request_repaint_after(Duration::from_millis(120));
        self.refresh(root);
        let f = &self.frame;
        let s = &f["state"];
        let fresh = self.updated.is_some_and(|t| {
            Some(t) >= self.started && t.elapsed().is_ok_and(|d| d.as_secs() < 15)
        });
        let stopped =
            !running || f["stop"].as_str().is_some_and(|v| !v.is_empty()) || f["stop"] == true;
        let state = if self.observer.is_some() {
            "只读观察"
        } else if stopped {
            "已暂停 · 最近一帧"
        } else if !fresh {
            "等待更新 · 最近一帧"
        } else {
            "驾驶中"
        };
        ui.horizontal(|ui| {
            ui.label(RichText::new(state).color(
                if self.observer.is_none() && (stopped || !fresh) {
                    GOLD
                } else {
                    MINT
                },
            ));
            if !s.is_null() {
                let phase = match s["phase"].as_str().unwrap_or("—") {
                    "play" => "出牌",
                    "pick" => "选杯",
                    "offer" => "酒单",
                    "rules" => "规则",
                    "discard" => "弃牌",
                    "target" => "目标",
                    "settlement" => "结算",
                    x => x,
                };
                ui.label(format!(
                    "第 {} 场   /   第 {} 回合   /   {phase}",
                    num(&s["round"]),
                    num(&s["turn"])
                ));
            }
        });
        if s.is_null() {
            ui.add_space(35.);
            ui.label("暂无公开决策帧。助手收到第一份局面后会在这里展示推演。");
            return;
        }
        let opts = list(&f["options"]);
        let active = recommended(f);
        let width = ui.available_width();
        let (r, _) = ui.allocate_exact_size(vec2(width, 344.), Sense::hover());
        let a = width * 0.285;
        let b = width * 0.325;
        let gap = (width * 0.044).min(58.);
        let x1 = r.left();
        let x2 = x1 + a + gap;
        let x3 = x2 + b + gap;
        let c = r.right() - x3;
        let y = r.top() + 29.;
        let left = Rect::from_min_size(pos2(x1, y), vec2(a, 310.));
        for (x, title) in [
            (x1, "01   公开局面".to_owned()),
            (x2, format!("02   候选行动  ·  前 {} 项", opts.len().min(5))),
            (x3, "03   所选行动推演".to_owned()),
        ] {
            ui.painter().text(
                pos2(x, r.top() + 3.),
                Align2::LEFT_TOP,
                title,
                FontId::proportional(15.),
                NOTE,
            );
        }
        let card = |i: usize| Rect::from_min_size(pos2(x2, y + i as f32 * 63.), vec2(b, 57.));
        let hit = opts.len().min(5);
        for i in 0..hit {
            if ui
                .interact(
                    card(i),
                    ui.make_persistent_id(("action", i)),
                    Sense::click(),
                )
                .on_hover_cursor(CursorIcon::PointingHand)
                .clicked()
            {
                self.selected = i
            }
        }
        for (i, o) in opts.iter().take(5).enumerate() {
            let rect = card(i);
            let chosen = self.selected == i;
            link(
                ui.painter(),
                left.right_center(),
                rect.left_center(),
                if chosen { ROSE } else { EDGES },
            );
            box_at(ui, rect, chosen, |ui| {
                ui.horizontal(|ui| {
                    let color = if chosen { TEXT } else { NOTE };
                    ui.allocate_ui_with_layout(
                        vec2(ui.available_width() - 62., 19.),
                        Layout::top_down(Align::Min),
                        |ui| {
                            let prefix = if active == Some(i) { "荐  " } else { "" };
                            line(
                                ui,
                                format!("{prefix}{}", o["title"].as_str().unwrap_or("—")),
                                15.,
                                color,
                            );
                        },
                    );
                    ui.label(RichText::new(num(&o["score"])).size(14.).color(NOTE));
                });
                bar(ui, o);
            });
        }
        box_at(ui, left, false, |ui| {
            for (name, k, m, color) in [
                ("我方", "player", "player_max", MINT),
                ("梵", "opponent", "opponent_max", GOLD),
            ] {
                line(
                    ui,
                    format!("{name}   {} / {}°", num(&s[k]), num(&s[m])),
                    17.,
                    color,
                );
                if let (Some(v), Some(cap)) = (s[k].as_f64(), s[m].as_f64().filter(|n| *n > 0.)) {
                    ui.add(
                        ProgressBar::new((v / cap) as f32)
                            .fill(color)
                            .desired_height(5.),
                    );
                }
            }
            line(
                ui,
                format!("生命 {}    硬币 {}", num(&s["lives"]), num(&s["coins"])),
                14.,
                NOTE,
            );
            ui.separator();
            line(ui, format!("酒单    {}", join(&s["drinks"])), 16., TEXT);
            line(ui, format!("左中右    {}", join(&s["known"])), 14., GOLD);
            line(ui, format!("规则    {}", join(&s["rules"])), 14., NOTE);
            ui.separator();
            let hand = list(&s["hand"]);
            line(
                ui,
                format!(
                    "手牌   {} / {} 可用",
                    hand.iter().filter(|v| v["usable"] == true).count(),
                    hand.len()
                ),
                14.,
                NOTE,
            );
            ui.horizontal_wrapped(|ui| {
                for h in hand {
                    ui.label(
                        RichText::new(h["name"].as_str().unwrap_or("？"))
                            .size(14.)
                            .color(if h["usable"] == true { MINT } else { NOTE }),
                    );
                }
            });
        });
        if let Some(o) = opts.get(self.selected) {
            let src = card(self.selected).right_center();
            let right = Rect::from_min_size(pos2(x3, y), vec2(c, 114.));
            link(ui.painter(), src, right.left_center(), ROSE);
            box_at(ui, right, false, |ui| {
                line(
                    ui,
                    if active == Some(self.selected) {
                        "本回合 · 推荐"
                    } else {
                        "本回合 · 对比"
                    },
                    15.,
                    TEXT,
                );
                bar(ui, o);
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 6.;
                    for (k, name, color) in OUTCOMES {
                        ui.label(
                            RichText::new(format!("{name}{}", pct(&o[k])))
                                .size(13.)
                                .color(color),
                        );
                    }
                });
                line(
                    ui,
                    format!(
                        "饮后   我 {}°     梵 {}°",
                        num(&o["player_after"]),
                        num(&o["opponent_after"])
                    ),
                    14.,
                    NOTE,
                );
                line(
                    ui,
                    format!(
                        "整场估算 {}    保底胜 {} ",
                        pct(&o["match_win"]),
                        pct(&o["forced_win"])
                    ),
                    13.,
                    NOTE,
                );
            });
            let branches = list(&o["branches"]);
            if branches.is_empty() {
                let seq = list(&o["sequence"])
                    .iter()
                    .skip(1)
                    .filter_map(Value::as_str)
                    .collect::<Vec<_>>()
                    .join(" → ");
                let rect = Rect::from_min_size(pos2(x3, y + 128.), vec2(c, 92.));
                link(ui.painter(), src, rect.left_center(), BLUE);
                box_at(ui, rect, false, |ui| {
                    line(ui, "后续行动", 14., BLUE);
                    ui.label(if seq.is_empty() {
                        o["reason"].as_str().unwrap_or("暂无后续分支")
                    } else {
                        &seq
                    });
                });
            }
            for (i, br) in branches.iter().take(3).enumerate() {
                let rect = Rect::from_min_size(pos2(x3, y + 122. + i as f32 * 65.), vec2(c, 58.));
                link(ui.painter(), src, rect.left_center(), BLUE);
                box_at(ui, rect, false, |ui| {
                    line(
                        ui,
                        format!(
                            "{}   {}",
                            pct(&br["probability"]),
                            br["label"].as_str().unwrap_or("分支")
                        ),
                        15.,
                        GOLD,
                    );
                    line(ui, br["next"].as_str().unwrap_or("—"), 14., TEXT);
                });
            }
        }
    }
}
