// SPDX-License-Identifier: GPL-3.0-only
//! Which renderer draws an sc-offline window: the launcher window (`scol-ui`) and the Rust in-game
//! menu (`scol-menu`) both open theirs through [`run`].
//!
//! wgpu is tried first. It picks the best graphics adapter it finds: hardware before software, and
//! Direct3D 12 before Vulkan before OpenGL, so a PC without a working GPU driver still gets a
//! window through the software adapter (WARP). OpenGL (glow) is the fallback when wgpu cannot start.
//!
//! OpenGL alone is not enough. On 2026-12-06, on an RTX 5070 Ti with NVIDIA driver 621.40, glow
//! created a GL 3.3 context and never presented a frame: the window stayed white. wgpu drew the
//! same window through Direct3D 12 and through Vulkan.
//!
//! `SC_OFFLINE_RENDERER=wgpu` or `SC_OFFLINE_RENDERER=glow` uses that renderer only, for a bug
//! report. `WGPU_BACKEND` (for example `dx12` or `vulkan`) still limits the wgpu backends.

use std::sync::Arc;

use eframe::egui_wgpu::WgpuSetup;
use eframe::wgpu;
pub use eframe::Renderer;

/// The environment variable that selects one renderer.
pub const ENV: &str = "SC_OFFLINE_RENDERER";

/// The renderers to try, in order, for a value of [`ENV`]. An unknown value is ignored, so a typo
/// still opens the window.
pub fn order(forced: Option<&str>) -> Vec<Renderer> {
    match forced.map(|v| v.trim().to_ascii_lowercase()).as_deref() {
        Some("wgpu") => vec![Renderer::Wgpu],
        Some("glow" | "opengl" | "gl") => vec![Renderer::Glow],
        _ => vec![Renderer::Wgpu, Renderer::Glow],
    }
}

/// [`order`] for this process's environment.
pub fn order_from_env() -> Vec<Renderer> {
    order(std::env::var(ENV).ok().as_deref())
}

/// How well an adapter suits a window; lower is better. Hardware before software, then Direct3D 12
/// (the path Windows presents with) before Vulkan before Metal before OpenGL.
pub fn rank(device: wgpu::DeviceType, backend: wgpu::Backend) -> (u8, u8) {
    let device = match device {
        wgpu::DeviceType::DiscreteGpu => 0,
        wgpu::DeviceType::IntegratedGpu => 1,
        wgpu::DeviceType::VirtualGpu => 2,
        wgpu::DeviceType::Other => 3,
        wgpu::DeviceType::Cpu => 4,
    };
    let backend = match backend {
        wgpu::Backend::Dx12 => 0,
        wgpu::Backend::Vulkan => 1,
        wgpu::Backend::Metal => 2,
        wgpu::Backend::Gl => 3,
        _ => 4,
    };
    (device, backend)
}

/// The best adapter that can draw to `surface`.
fn pick(
    adapters: &[wgpu::Adapter],
    surface: Option<&wgpu::Surface<'_>>,
) -> Result<wgpu::Adapter, String> {
    adapters
        .iter()
        .filter(|a| surface.is_none_or(|s| a.is_surface_supported(s)))
        .min_by_key(|a| {
            let info = a.get_info();
            rank(info.device_type, info.backend)
        })
        .cloned()
        .ok_or_else(|| "no graphics adapter can draw this window".to_string())
}

/// `options` set up to draw with `renderer`.
pub fn with_renderer(
    mut options: eframe::NativeOptions,
    renderer: Renderer,
) -> eframe::NativeOptions {
    options.renderer = renderer;
    if let WgpuSetup::CreateNew(setup) = &mut options.wgpu_options.wgpu_setup {
        setup.native_adapter_selector = Some(Arc::new(pick));
    }
    options
}

/// Opens a window with the first renderer of `order` that starts, and blocks until it closes.
/// `options` and `creator` are called once per renderer tried. An error from the app itself (a
/// font that does not load, for example) ends the attempt at once: another renderer would fail the
/// same way.
pub fn run<'a>(
    app_name: &str,
    order: &[Renderer],
    mut options: impl FnMut() -> eframe::NativeOptions,
    mut creator: impl FnMut() -> eframe::AppCreator<'a>,
) -> Result<(), String> {
    let mut failed = Vec::new();
    for &renderer in order {
        match eframe::run_native(app_name, with_renderer(options(), renderer), creator()) {
            Ok(()) => return Ok(()),
            Err(e @ eframe::Error::AppCreation(_)) => return Err(e.to_string()),
            Err(e) => {
                eprintln!("{app_name}: the {renderer} renderer did not start: {e}");
                failed.push(format!("{renderer}: {e}"));
            }
        }
    }
    Err(if failed.is_empty() {
        "no renderer to try".to_string()
    } else {
        failed.join("; ")
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wgpu_first_then_opengl() {
        assert_eq!(order(None), [Renderer::Wgpu, Renderer::Glow]);
        assert_eq!(order(Some("")), [Renderer::Wgpu, Renderer::Glow]);
        assert_eq!(order(Some("vulkan")), [Renderer::Wgpu, Renderer::Glow]);
    }

    #[test]
    fn the_variable_forces_one_renderer() {
        assert_eq!(order(Some("wgpu")), [Renderer::Wgpu]);
        assert_eq!(order(Some(" GLOW ")), [Renderer::Glow]);
        assert_eq!(order(Some("opengl")), [Renderer::Glow]);
    }

    #[test]
    fn hardware_before_software_and_direct3d_before_vulkan() {
        use wgpu::{Backend, DeviceType};
        let mut ranked = [
            (DeviceType::Cpu, Backend::Dx12),
            (DeviceType::DiscreteGpu, Backend::Gl),
            (DeviceType::IntegratedGpu, Backend::Dx12),
            (DeviceType::DiscreteGpu, Backend::Vulkan),
            (DeviceType::DiscreteGpu, Backend::Dx12),
        ];
        ranked.sort_by_key(|&(d, b)| rank(d, b));
        assert_eq!(
            ranked,
            [
                (DeviceType::DiscreteGpu, Backend::Dx12),
                (DeviceType::DiscreteGpu, Backend::Vulkan),
                (DeviceType::DiscreteGpu, Backend::Gl),
                (DeviceType::IntegratedGpu, Backend::Dx12),
                (DeviceType::Cpu, Backend::Dx12),
            ]
        );
    }

    #[test]
    fn wgpu_options_carry_the_adapter_choice() {
        let options = with_renderer(eframe::NativeOptions::default(), Renderer::Wgpu);
        assert_eq!(options.renderer, Renderer::Wgpu);
        let WgpuSetup::CreateNew(setup) = &options.wgpu_options.wgpu_setup else {
            panic!("the default wgpu setup creates its own instance");
        };
        assert!(setup.native_adapter_selector.is_some());
        assert_eq!(
            with_renderer(eframe::NativeOptions::default(), Renderer::Glow).renderer,
            Renderer::Glow
        );
    }
}
