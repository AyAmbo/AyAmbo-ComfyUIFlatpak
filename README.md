# AyAmbo ComfyUI Flatpak

An unofficial Flatpak for the [ComfyUI](https://github.com/Comfy-Org/ComfyUI) web interface on x86_64 Linux.

**v0.8** includes [ComfyUI 0.49.0](https://github.com/Comfy-Org/ComfyUI/tree/81ede5430d11d1b4020e8bf0d84fbf990896696e), ComfyUI-Manager 4.6 (enabled by default) and PyTorch 2.13.0 with CUDA 13. No models are bundled.

[Install](#install-or-update) · [Models and files](#models-and-files) · [ComfyUI updates](#comfyui-updates) · [Custom node dependencies](#custom-node-dependencies) · [Repair commands](#repair-commands) · [Profiles and GPUs](#profiles-and-gpus)

## Install or update

You need Flatpak, `zstd` and the Freedesktop 25.08 runtime. For GPU acceleration, use an NVIDIA driver that supports CUDA 13 and the matching Flatpak extension.

<details>
<summary>Install the prerequisites on Debian or Ubuntu</summary>

```bash
sudo apt install flatpak zstd
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak install --user flathub org.freedesktop.Platform//25.08
```

</details>

**Before upgrading**, close ComfyUI and back up `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/`. Back up any linked model folders separately.

Download both parts (`.part-000` and `.part-001`) and all three `.sha256` files from the same [release](https://github.com/AyAmbo/AyAmbo-ComfyUIFlatpak/releases) into an empty folder. Allow about 10 GB to download and unpack the files, plus space for the installed app and runtime.

Run these commands in that folder. Stop if a checksum fails.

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

Open <http://127.0.0.1:8188> in your browser. Press `Ctrl+C` in the terminal to stop the server.

## Models and files

The default profile stores its files in `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/data/ComfyUI/`.

| Files | Folder |
| --- | --- |
| Checkpoints | `models/checkpoints/` |
| Diffusion models | `models/diffusion_models/` |
| LoRAs | `models/loras/` |
| VAEs | `models/vae/` |
| Text encoders | `models/text_encoders/` |
| Saved workflows | `user/default/workflows/` |
| Input and output | `input/` and `output/` |
| Custom nodes | `custom_nodes/` |

For additional model folders, edit `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/config/ComfyUI/extra_model_paths.yaml`. The Flatpak needs read access to those folders.

## ComfyUI updates

**Automatic ComfyUI updates are off by default.** v0.8 starts with ComfyUI 0.49.0. If you have v0.7 or earlier, install v0.8 to get the update menu.

Right-click the app icon and choose **Manage ComfyUI updates**, or open the menu from a terminal.

```bash
flatpak run io.github.AyAmbo.ComfyUIFlatpak --updates
```

| Key | Action |
| --- | --- |
| `1` | Check for a newer stable release without installing it. |
| `2` | Install the latest stable release once, without changing your update preference. |
| `3` | Turn automatic updates on or off for this profile. When enabled, the launcher checks for and installs updates at startup, at most once every 24 hours. |
| `4` | After an update, switch back to the previous version and its asset catalog. This turns automatic updates off. |

You can check while ComfyUI is running. Stop the server before making changes. If an automatic update fails, ComfyUI starts with the last working version.

Rollback leaves your models, workflows, settings, custom nodes and their Python packages in place. If you use `--database-url`, back up that database separately.

Use ComfyUI-Manager to install and update custom nodes. Python, PyTorch and CUDA updates come with new Flatpak releases.

<details>
<summary>Check the active version or try the bundled version</summary>

Flatpak shows the bundled version. `status` shows the active version, database path and last update error.

```bash
flatpak run --command=comfyui-update io.github.AyAmbo.ComfyUIFlatpak status
```

This starts the bundled version with its own catalog for one launch.

```bash
flatpak run --env=COMFYUI_FLATPAK_BUNDLED=1 io.github.AyAmbo.ComfyUIFlatpak
```

</details>

## Custom node dependencies

On startup, the launcher installs dependencies from new or changed `requirements*.txt` files in `custom_nodes/`. This runs even when automatic ComfyUI updates are off. Only install nodes you trust.

**Close ComfyUI before changing packages.** These examples use the default profile. [Named profiles](#profiles-and-gpus) have their own packages.

### Retry all requirements

If a node still reports missing packages, retry all requirements. The repair command ignores the success markers in `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/data/ComfyUI/user/__flatpak_requirements/`, so you can leave them in place.

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak requirements
```

Packages that already meet the requirements are skipped. Core packages such as PyTorch keep their current versions.

### Install a missing Python package

If the log says `ModuleNotFoundError: No module named 'accelerate'`, install `accelerate` inside the Flatpak and restart ComfyUI.

```bash
flatpak run --command=comfyui-pip io.github.AyAmbo.ComfyUIFlatpak install accelerate
```

`comfyui-pip` installs packages in `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/data/python/`. Your system Python stays unchanged.

<details>
<summary>Install one node’s requirements or check for conflicts</summary>

Replace `NODE` with the folder name under `custom_nodes/`. Review the file first. Manual installs can override packages the automatic installer protects.

```bash
flatpak run --command=comfyui-pip io.github.AyAmbo.ComfyUIFlatpak install -r "$HOME/.var/app/io.github.AyAmbo.ComfyUIFlatpak/data/ComfyUI/custom_nodes/NODE/requirements.txt"
```

Check for missing or incompatible packages.

```bash
flatpak run --command=comfyui-pip io.github.AyAmbo.ComfyUIFlatpak check
```

</details>

<details>
<summary>Skip automatic dependency installation for one launch</summary>

```bash
flatpak run --env=COMFYUI_FLATPAK_AUTO_INSTALL_REQUIREMENTS=0 io.github.AyAmbo.ComfyUIFlatpak
```

Enabled custom nodes still load.

</details>

## Repair commands

Stop the profile before running repairs. Use `--help` to list the available commands.

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak --help
```

<details>
<summary>List, disable, restore or update custom nodes</summary>

List enabled and disabled nodes. Replace `NODE` below with a folder name from the list.

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak nodes list
```

Disable a node by moving it to `.flatpak-disabled-nodes/` in the same profile.

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak nodes disable "NODE"
```

Restore the node without overwriting an existing folder.

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak nodes restore "NODE"
```

Update one node, or replace `NODE` with `--all` to try all enabled nodes. The updater skips nodes with local changes and only accepts Git fast-forward updates.

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak nodes update "NODE"
```

</details>

<details>
<summary>Back up and rebuild the profile’s Python packages</summary>

`reset-packages` moves the profile’s Python packages to a backup, then reinstalls the dependencies listed by your custom nodes. Models, workflows, settings and node code stay in place.

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak reset-packages
```

You may need to reinstall packages you added manually. The default profile’s backups are in `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/data/comfyui-flatpak-package-backups/default/`.

To undo the reset, replace `BACKUP_NAME` with the name printed in the terminal. Restore backs up the current packages first.

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak restore-packages BACKUP_NAME
```

</details>

## Profiles and GPUs

Each profile has its own models, workflows, nodes, Python packages and update settings. Start a second instance with the profile `test` on port 8189.

```bash
flatpak run io.github.AyAmbo.ComfyUIFlatpak --profile test --port 8189
```

Open <http://127.0.0.1:8189>. The profile uses `data/ComfyUI-profiles/test/` and `data/python-profiles/test/` under `~/.var/app/io.github.AyAmbo.ComfyUIFlatpak/`.

<details>
<summary>Update ComfyUI or repair packages in the test profile</summary>

The launcher and `comfyui-repair` accept `--profile test` after the app ID.

```bash
flatpak run io.github.AyAmbo.ComfyUIFlatpak --profile test --updates
```

```bash
flatpak run --command=comfyui-repair io.github.AyAmbo.ComfyUIFlatpak --profile test requirements
```

For `comfyui-pip` and `comfyui-uv`, set `COMFYUI_FLATPAK_PROFILE` before the app ID.

```bash
flatpak run --env=COMFYUI_FLATPAK_PROFILE=test --command=comfyui-pip io.github.AyAmbo.ComfyUIFlatpak install accelerate
```

```bash
flatpak run --env=COMFYUI_FLATPAK_PROFILE=test --command=comfyui-uv io.github.AyAmbo.ComfyUIFlatpak pip list
```

To install a package with `uv`, replace `pip list` with `pip install humanize`. Use `comfyui-pip` for dependency checks because `uv pip check` and `uv pip tree` can miss profile packages.

</details>

<details>
<summary>Run two profiles on separate NVIDIA GPUs</summary>

Run each command in a separate terminal with a free port.

```bash
flatpak run --env=CUDA_VISIBLE_DEVICES=0 io.github.AyAmbo.ComfyUIFlatpak --profile gpu0 --port 8188
```

```bash
flatpak run --env=CUDA_VISIBLE_DEVICES=1 io.github.AyAmbo.ComfyUIFlatpak --profile gpu1 --port 8189
```

</details>

<details>
<summary>Troubleshoot ComfyUI-MultiGPU loader errors</summary>

If only the ComfyUI-MultiGPU loaders fail, try disabling DynamicVRAM for one launch.

```bash
flatpak run io.github.AyAmbo.ComfyUIFlatpak --disable-dynamic-vram
```

</details>

## Uninstall

Remove the Flatpak and keep your profiles, models and workflows.

```bash
flatpak uninstall --user io.github.AyAmbo.ComfyUIFlatpak
```

---

[Flatpak manifest](io.github.AyAmbo.ComfyUIFlatpak.yml) · [GPL-3.0-or-later](LICENSE)
