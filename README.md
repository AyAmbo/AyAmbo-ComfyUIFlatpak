# AyAmbo ComfyUI Flatpak

An unofficial Flatpak for the [ComfyUI](https://github.com/Comfy-Org/ComfyUI) web interface on x86_64 Linux.

**v0.8** includes [ComfyUI 0.49.0](https://github.com/Comfy-Org/ComfyUI/tree/81ede5430d11d1b4020e8bf0d84fbf990896696e), ComfyUI-Manager 4.6 and PyTorch 2.13.0 with CUDA 13. No models are bundled.

## Install or update

You need Flatpak, `zstd` and the Freedesktop 25.08 runtime. For GPU acceleration, use an NVIDIA driver that supports CUDA 13.

<details>
<summary>Install the prerequisites on Debian or Ubuntu</summary>

```bash
sudo apt install flatpak zstd
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak install --user flathub org.freedesktop.Platform//25.08
```

</details>

**Before upgrading**, close ComfyUI and back up `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/` and any linked model folders.

From [Releases](https://github.com/AyAmbo/AyAmbo-ComfyUIFlatpak/releases), download both parts (`.part-000` and `.part-001`) and all three `.sha256` files for the same version into an empty folder. Allow about 10 GB to download and unpack the files, plus space for the app and runtime.

Run these commands in that folder. If a checksum fails, stop and check your downloads.

```bash
sha256sum -c AyAmbo-ComfyUIFlatpak.flatpak.zst.parts.sha256 &&
cat AyAmbo-ComfyUIFlatpak.flatpak.zst.part-000 AyAmbo-ComfyUIFlatpak.flatpak.zst.part-001 > AyAmbo-ComfyUIFlatpak.flatpak.zst &&
sha256sum -c AyAmbo-ComfyUIFlatpak.flatpak.zst.sha256 &&
zstd -d AyAmbo-ComfyUIFlatpak.flatpak.zst &&
sha256sum -c AyAmbo-ComfyUIFlatpak.flatpak.sha256 &&
flatpak install --user --reinstall ./AyAmbo-ComfyUIFlatpak.flatpak
```

## Start

```bash
flatpak run io.github.AyAmbo.ComfyUIFlatpak
```

Open <http://127.0.0.1:8188> in your browser.

The default profile stores its files in `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/data/ComfyUI/`.

| Files | Folder |
| --- | --- |
| Checkpoints | `models/checkpoints/` |
| LoRAs | `models/loras/` |
| Saved workflows | `user/default/workflows/` |
| Generated images | `output/` |
| Custom nodes | `custom_nodes/` |

## ComfyUI updates

**Automatic updates are off by default.** The first launch uses the bundled version. Upgrading from v0.7 or earlier adds the update menu.

Right-click the app icon and choose **Manage ComfyUI updates**, or open the menu from a terminal.

```bash
flatpak run io.github.AyAmbo.ComfyUIFlatpak --updates
```

| Key | Action |
| --- | --- |
| `1` | Check for a newer stable release without installing it. |
| `2` | Install the latest stable release once, without changing your automatic update setting. |
| `3` | Turn automatic updates on or off. When enabled, the launcher checks and installs updates at startup, at most once every 24 hours. |
| `4` | Switch back to the previous version and turn off automatic updates. This option appears after an update. |

You can check while ComfyUI is running. Close the profile before making changes. If an automatic update fails, ComfyUI starts with the last working version.

Rolling back reopens the previous asset catalog. Your models, workflows, settings and custom nodes stay as they are. If you use `--database-url`, back up that database separately.

Use ComfyUI-Manager to update custom nodes. Updates to Python, PyTorch and CUDA come with new Flatpak releases.

## Profiles

Each profile has its own models, workflows, custom nodes and update settings. This starts a second instance on port 8189 with the profile `test`.

```bash
flatpak run io.github.AyAmbo.ComfyUIFlatpak --profile test --port 8189
```

Its files are in `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/data/ComfyUI-profiles/test/`. To manage its updates, add `--profile test` before `--updates`.

## Troubleshooting

### Missing custom node dependencies

The launcher installs Python dependencies automatically, so only use nodes you trust. If a package is missing, close ComfyUI and retry the installation.

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak requirements
```

Replace `requirements` with `--help` to see the other repair options.

### ComfyUI-MultiGPU loader errors

If a workflow runs with the default loaders but fails with ComfyUI-MultiGPU, try disabling DynamicVRAM for one launch.

```bash
flatpak run io.github.AyAmbo.ComfyUIFlatpak --disable-dynamic-vram
```

### Flatpak and ComfyUI show different versions

Flatpak shows the bundled version. The `status` command shows the active version and any error from the last update.

```bash
flatpak run --command=comfyui-update io.github.AyAmbo.ComfyUIFlatpak status
```

---

[Flatpak manifest](io.github.AyAmbo.ComfyUIFlatpak.yml) · [GPL-3.0-or-later](LICENSE)
