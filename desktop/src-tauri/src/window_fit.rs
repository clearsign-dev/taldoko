//! Size the Mac review window once, after AppKit has added the title bar.
//! Tauri's initial overflow check works with the requested content size.
//! The visible frame can also change when the app takes focus on relaunch.

/// Return a content length and frame origin in physical pixels. Prefer a
/// small gap on either side, then give it up before shrinking below the
/// configured minimum. If the minimum doesn't fit, keep the leading edge
/// (and the title bar) reachable.
fn axis(origin: i32, available: u32, outer: u32, inner: u32, scale: f64) -> (u32, i32) {
    let frame = outer.saturating_sub(inner);
    let minimum = (360.0 * scale).ceil() as u32;
    let padding = (16.0 * scale).round() as u32;
    let capacity = available.saturating_sub(frame);
    let size = inner.min(capacity.saturating_sub(padding).max(minimum));
    let offset = capacity.saturating_sub(size) / 2;
    (size, origin.saturating_add(offset as i32))
}

#[cfg(target_os = "macos")]
pub(super) fn fit(window: &tauri::WebviewWindow) -> tauri::Result<()> {
    use tauri::{PhysicalPosition, PhysicalSize};

    let Some(monitor) = window.current_monitor()? else {
        return Ok(());
    };
    if window.is_fullscreen()? {
        return Ok(());
    }
    let area = monitor.work_area();
    let inner = window.inner_size()?;
    let outer = window.outer_size()?;
    let scale = monitor.scale_factor();
    let (width, x) = axis(
        area.position.x,
        area.size.width,
        outer.width,
        inner.width,
        scale,
    );
    let (height, y) = axis(
        area.position.y,
        area.size.height,
        outer.height,
        inner.height,
        scale,
    );
    let size = PhysicalSize::new(width, height);
    if size != inner {
        window.set_size(size)?;
    }
    window.set_position(PhysicalPosition::new(x, y))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn relaunched_window_with_three_points_below_the_work_area() {
        // Hosted Mac, 1024 x 768 display. The usable vertical interval is 31..705.
        assert_eq!(axis(31, 674, 677, 645, 1.0), (626, 39));
        assert_eq!(axis(0, 1024, 1024, 1024, 1.0), (1008, 8));
    }

    #[test]
    fn preserves_the_requested_size_and_handles_displays_to_the_left() {
        assert_eq!(axis(-1920, 1920, 1180, 1180, 1.0), (1180, -1550));
        assert_eq!(axis(31, 1050, 932, 900, 1.0), (900, 90));
        assert_eq!(axis(62, 1348, 1354, 1290, 2.0), (1252, 78));
    }

    #[test]
    fn margins_yield_to_minimum_size_before_the_window_overflows() {
        assert_eq!(axis(31, 400, 600, 568, 1.0), (360, 35));
        assert_eq!(axis(31, 392, 600, 568, 1.0), (360, 31));
        assert_eq!(axis(31, 350, 600, 568, 1.0), (360, 31));
        assert_eq!(axis(31, 0, 600, 568, 1.0), (360, 31));
    }

    #[test]
    fn fits_once_and_stays_put_over_a_range_of_display_sizes() {
        for scale in [1, 2] {
            for frame in [0, 22, 28, 32, 40] {
                let bar = frame * scale;
                for room in 360 * scale + bar..=2160 * scale {
                    let content = 900 * scale;
                    let measure = |inner| axis(-750, room, inner + bar, inner, f64::from(scale));
                    let (length, pos) = measure(content);
                    assert!((360 * scale..=content).contains(&length));
                    assert!(pos >= -750 && pos + (length + bar) as i32 <= -750 + room as i32);
                    assert_eq!(measure(length), (length, pos));
                }
            }
        }
    }
}
