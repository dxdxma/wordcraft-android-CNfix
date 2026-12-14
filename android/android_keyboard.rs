//! Android keyboard visibility follows explicit taps, not focus alone.
use super::{AndroidApp, IME_BRIDGE, show_keyboard};
use egui::{Context, Id, Pos2, Rect};

pub(super) struct Keyboard {
    app: AndroidApp,
    pending: Option<(Pos2, f64)>,
    requested: bool,
    blur_since: Option<f64>,
}

impl Keyboard {
    pub(super) fn new(app: AndroidApp) -> Self {
        Self { app, pending: None, requested: false, blur_since: None }
    }
}

#[derive(Clone, Default)]
pub(super) struct Page {
    pub canvas: Option<Id>,
    pub tapped: bool,
    pub editable: bool,
    pub rect: Option<Rect>,
}

pub(super) fn note(ctx: &Context, page: Page) {
    ctx.data_mut(|d| d.insert_temp(Id::unique("android.ime.page"), page));
}

impl egui::Plugin for Keyboard {
    fn debug_name(&self) -> &'static str { "WordCraft Android keyboard" }

    // The framework publishes ordinary text fields at end_pass, after App::ui.
    fn output_hook(&mut self, ctx: &Context, output: &mut egui::FullOutput) {
        if !IME_BRIDGE { return; }
        let page = ctx.data_mut(|d| d.remove_temp::<Page>(Id::unique("android.ime.page"))).unwrap_or_default();
        let (now, focused, pressed, click) = ctx.input(|i| {
            let tap = i.pointer.button_released(egui::PointerButton::Primary) && i.pointer.any_click();
            (i.time, i.focused, i.pointer.primary_pressed(), if tap { i.pointer.interact_pos() } else { None })
        });
        let font_editor = ctx.data(|d| d.get_temp::<Id>(Id::unique("android.font_editor")));
        ctx.data_mut(|d| d.remove::<Id>(Id::unique("android.font_editor")));
        let search_closed = ctx.data_mut(|d| d.remove_temp::<bool>(Id::unique("android.search_closed"))).unwrap_or(false);
        if !focused {
            self.pending = None;
            self.requested = false;
            return;
        }
        if pressed { self.pending = None; }
        if let Some(pos) = click {
            // A newly focused field can publish its rect one pass after the click.
            self.pending = Some((pos, now + 0.20));
        }
        let field = output.platform_output.ime.as_ref().filter(|ime|
            Some(ime.owner) != page.canvas && ime.rect.is_positive() &&
            ctx.memory(|m| m.focused() == Some(ime.owner)));
        let field_tap = self.pending.is_some_and(|(pos, until)| now <= until && field.is_some_and(|ime| {
            ime.rect.contains(pos) || ctx.read_response(ime.owner).is_some_and(|r| r.rect.contains(pos))
        }));
        let page_tap = page.editable && (page.tapped ||
            click.is_some_and(|pos| page.rect.is_some_and(|r| r.contains(pos))
                && ctx.layer_id_at(pos).is_none_or(|layer| layer.order == egui::Order::Background)));
        let font_tap = font_editor.is_some_and(|id| click.is_some() && ctx.memory(|m| m.focused() == Some(id)));
        // Do not hide between pointer down and the next editor publishing its IME.
        let holding = ctx.input(|i| i.pointer.button_down(egui::PointerButton::Primary));
        if field.is_some() || page.editable || holding || click.is_some() {
            self.blur_since = None;
        }
        if search_closed && !field_tap && !font_tap && !page_tap && click.is_none() && !holding {
            self.pending = None;
            show_keyboard(&self.app, false);
            self.requested = false;
        } else if field_tap || font_tap || page_tap {
            // Re-tapping a focused field must work even after the user hid the IME.
            self.pending = None;
            show_keyboard(&self.app, true);
            self.requested = true;
        } else if self.pending.is_some_and(|(_, until)| now < until) {
            ctx.request_repaint_after(std::time::Duration::from_millis(16));
        } else {
            let outside = self.pending.take().is_some();
            let blurred = self.requested && !holding && field.is_none() && !page.editable;
            let elapsed = if blurred { now - *self.blur_since.get_or_insert(now) } else { 0.0 };
            if blurred && elapsed < 0.2 {
                ctx.request_repaint_after(std::time::Duration::from_millis(30));
            }
            if self.requested && (outside || elapsed >= 0.2) {
                show_keyboard(&self.app, false);
                self.requested = false;
            }
        }
        if field.is_some() || (self.requested && page.editable) {
            ctx.request_repaint_after(std::time::Duration::from_millis(100));
        }
    }
}
