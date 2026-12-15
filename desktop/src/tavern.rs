//! Shared, local artwork and decorative marks for the native shell. No game access.
use eframe::egui::*;
use std::time::Duration;

pub const BG: Color32 = Color32::from_rgb(19, 12, 22);
pub const PANEL: Color32 = Color32::from_rgb(37, 24, 36);
pub const BORDER: Color32 = Color32::from_rgb(101, 63, 81);
pub const TEAL: Color32 = Color32::from_rgb(102, 246, 217);
pub const TEXT: Color32 = Color32::from_rgb(255, 244, 231);
pub const NOTE: Color32 = Color32::from_rgb(216, 190, 202);
pub const PEACH: Color32 = Color32::from_rgb(255, 197, 117);
pub const ROSE: Color32 = Color32::from_rgb(255, 111, 164);
pub const HOT: Color32 = Color32::from_rgb(255, 71, 137);
pub const INK: Color32 = Color32::from_rgb(29, 6, 21);
pub const SOFT: Color32 = Color32::from_rgb(59, 36, 53);

pub fn load(ctx: &Context) -> (TextureHandle, TextureHandle) {
    let art = image::load_from_memory(include_bytes!("../../pukey/panel/art/tavern.jpg"))
        .expect("embedded tavern")
        .into_rgb8();
    // The backdrop never moves. Blur its refraction once, not on every frame.
    let strip = image::imageops::crop_imm(&art, 0, 0, art.width(), (art.height() / 5).max(1));
    let small = image::imageops::resize(
        &strip.to_image(),
        384,
        36,
        image::imageops::FilterType::Triangle,
    );
    let mut frost = image::imageops::blur(&small, 5.5);
    for (x, y, px) in frost.enumerate_pixels_mut() {
        let grain = ((x * 193 + y * 79 + x * y * 107) % 11) as i16 - 5;
        for c in &mut px.0 {
            *c = (*c as i16 + grain).clamp(0, 255) as u8;
        }
    }
    let glass = ctx.load_texture(
        "frost",
        ColorImage::from_rgb([384, 36], &frost),
        TextureOptions::LINEAR,
    );
    let art = ctx.load_texture(
        "tavern",
        ColorImage::from_rgb([art.width() as usize, art.height() as usize], &art),
        TextureOptions::LINEAR,
    );
    (art, glass)
}

pub fn diamond(p: &Painter, at: Pos2, radius: f32, c: Color32) {
    p.add(Shape::convex_polygon(
        vec![
            at - vec2(radius * 0.68, 0.),
            at - vec2(0., radius),
            at + vec2(radius * 0.68, 0.),
            at + vec2(0., radius),
        ],
        c,
        Stroke::NONE,
    ));
}

fn sparkle(p: &Painter, at: Pos2, r: f32, c: Color32) {
    for i in [1., -1.] {
        p.add(Shape::convex_polygon(
            vec![
                at + vec2(-r * 0.20, 0.),
                at + vec2(r * 0.20, 0.),
                at + vec2(0., r * i),
            ],
            c,
            Stroke::NONE,
        ));
        p.add(Shape::convex_polygon(
            vec![
                at + vec2(0., -r * 0.17),
                at + vec2(0., r * 0.17),
                at + vec2(r * i * 0.76, 0.),
            ],
            c,
            Stroke::NONE,
        ));
    }
}

pub fn crest(ui: &mut Ui) {
    let (r, _) = ui.allocate_exact_size(vec2(43., 45.), Sense::hover());
    let p = ui.painter();
    let pt = |x, y| r.min + vec2(x, y);
    let fg = Stroke::new(2.25, PEACH);
    p.add(Shape::convex_polygon(
        vec![pt(4., 11.), pt(38., 11.), pt(21., 28.)],
        HOT,
        Stroke::NONE,
    ));
    p.add(Shape::line(
        vec![
            pt(12., 6.),
            pt(3., 6.),
            pt(21., 26.),
            pt(39., 6.),
            pt(29., 6.),
        ],
        fg,
    ));
    p.line_segment([pt(21., 26.), pt(21., 39.)], fg);
    p.line_segment([pt(11., 39.), pt(31., 39.)], fg);
    sparkle(p, pt(21., 10.), 9., TEXT);
}

pub fn ground(ui: &Ui, art: &TextureHandle, glass: &TextureHandle) {
    let r = ui.ctx().screen_rect();
    let p = ui.painter();
    p.image(
        art.id(),
        r,
        Rect::from_min_max(pos2(0., 0.), pos2(0.41, 0.98)),
        Color32::from_white_alpha(51),
    );
    let bar = Rect::from_min_size(r.min, vec2(r.width(), 78.));
    p.image(
        glass.id(),
        bar,
        Rect::from_min_max(Pos2::ZERO, pos2(1., 1.)),
        Color32::from_white_alpha(151),
    );
    let mut tint = Mesh::default();
    for (at, color) in [
        (bar.left_top(), [139, 89, 114, 130]),
        (bar.right_top(), [104, 54, 84, 131]),
        (bar.left_bottom(), [49, 27, 45, 179]),
        (bar.right_bottom(), [38, 18, 33, 171]),
    ] {
        tint.colored_vertex(
            at,
            Color32::from_rgba_unmultiplied(color[0], color[1], color[2], color[3]),
        );
    }
    tint.add_triangle(0, 1, 2);
    tint.add_triangle(1, 3, 2);
    p.add(Shape::mesh(tint));
    for (y, alpha) in [(bar.top() + 0.5, 68), (bar.bottom() - 0.5, 47)] {
        p.hline(
            bar.x_range(),
            y,
            Stroke::new(1., Color32::from_white_alpha(alpha)),
        );
    }
}

// Side-to-side fade. The portrait is static; only the surrounding sparks pulse.
pub fn banner(ui: &Ui, r: Rect, art: &TextureHandle, motion: bool) {
    let p = ui.painter().with_clip_rect(r.intersect(ui.clip_rect()));
    let shade = Color32::from_rgb(40, 17, 31);
    p.rect_filled(r, 5., shade);
    p.image(
        art.id(),
        r,
        Rect::from_min_max(pos2(0., 0.46), pos2(0.405, 0.66)),
        Color32::from_white_alpha(165),
    );
    let w = (r.height() * 2.33).min(r.width() * 0.52);
    let hero = Rect::from_min_size(r.right_top() - vec2(w, 0.), vec2(w, r.height()));
    p.image(
        art.id(),
        hero,
        Rect::from_min_max(pos2(0., 0.025), pos2(1., 0.669)),
        Color32::WHITE,
    );
    let mut mesh = Mesh::default();
    for (x, a) in [
        (hero.left() - 56., 0),
        (hero.left(), 255),
        (hero.left() + w * 0.41, 240),
        (hero.left() + w * 0.64, 0),
    ] {
        for y in [r.top(), r.bottom()] {
            mesh.colored_vertex(pos2(x, y), Color32::from_rgba_unmultiplied(40, 17, 31, a))
        }
    }
    for i in [0, 2, 4] {
        mesh.add_triangle(i, i + 1, i + 2);
        mesh.add_triangle(i + 1, i + 3, i + 2)
    }
    p.add(Shape::mesh(mesh));
    let t = if motion {
        ui.ctx().request_repaint_after(Duration::from_millis(80));
        ui.input(|i| i.time) as f32
    } else {
        0.
    };
    for (i, (u, v)) in [
        (0.44, 0.24),
        (0.51, 0.77),
        (0.965, 0.14),
        (0.57, 0.35),
        (0.39, 0.57),
    ]
    .iter()
    .enumerate()
    {
        let f = (t * 1.6 + i as f32 * 4.).cos();
        sparkle(
            &p,
            hero.min + vec2(w * u, r.height() * v),
            6. + 3. * f,
            if i % 2 == 0 { PEACH } else { ROSE },
        );
    }
    p.rect_stroke(
        r,
        4.,
        Stroke::new(1., Color32::from_rgb(145, 74, 96)),
        StrokeKind::Inside,
    );
    p.rect_filled(Rect::from_min_size(r.min, vec2(3., r.height())), 0., HOT);
    for at in [r.left_top() + vec2(3., 6.), r.left_bottom() + vec2(3., -6.)] {
        diamond(&p, at, 4., PEACH);
    }
}

pub fn brush(p: &Painter, r: Rect, color: Color32) {
    let pt = |x: f32, y: f32| r.min + vec2(x * r.width(), y * r.height());
    p.add(Shape::convex_polygon(
        vec![pt(0., 0.08), pt(1., 0.), pt(0.96, 0.95), pt(0.035, 1.)],
        color,
        Stroke::NONE,
    ));
    for (v, a, b) in [
        (0.18, 0., 0.99),
        (0.39, 0.01, 1.),
        (0.69, 0., 0.98),
        (0.88, 0.01, 1.),
    ] {
        p.line_segment([pt(a, v), pt(b, v - 0.06)], Stroke::new(2., color));
    }
}
