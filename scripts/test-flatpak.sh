#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
APP_ID=io.github.AyAmbo.ComfyUIFlatpak
# Never launch validation against the user's default profile.
PROFILE="${COMFYUI_FLATPAK_TEST_PROFILE:-flatpak-smoke-$(date +%s)-$$}"
PROFILE="$(printf '%s' "$PROFILE" | tr -c 'A-Za-z0-9_.-' '_' | sed 's/^_*//; s/_*$//')"
case "$PROFILE" in
  ''|default|.|..)
    echo "Choose a non-default named test profile." >&2
    exit 2
    ;;
esac
RUN=(flatpak run "--env=COMFYUI_FLATPAK_PROFILE=$PROFILE" --env=COMFYUI_FLATPAK_BUNDLED=1)
echo "Test profile: $PROFILE (retained for inspection)"

echo "== Python/GPU/import test =="
"${RUN[@]}" --command=sh "$APP_ID" -lc 'export PYTHONUSERBASE="$XDG_DATA_HOME/python-profiles/$COMFYUI_FLATPAK_PROFILE"; export PYTHONPATH=/app/share/comfyui; python3 - <<'"'"'PY'"'"'
import sys
import importlib.metadata as metadata
from pathlib import Path
from packaging.requirements import Requirement
import comfyui_version
import torch
print("python", sys.version)
print("ComfyUI", comfyui_version.__version__)
assert comfyui_version.__version__ == "0.49.0"
root = Path("/app/share/comfyui")
assert not (root / ".git").exists(), "Do not ship an updatable Manager checkout"
for filename in ("requirements.txt", "manager_requirements.txt"):
    for line in (root / filename).read_text().splitlines():
        spec = line.partition("#")[0].strip()
        if not spec:
            continue
        req = Requirement(spec)
        if not req.marker or req.marker.evaluate():
            assert req.specifier.contains(metadata.version(req.name), prereleases=True), spec
print("Bundled core and Manager requirements verified")
print("torch", torch.__version__)
print("cuda available", torch.cuda.is_available())
assert torch.cuda.is_available(), "CUDA is required by this GPU smoke test"
print("cuda device count", torch.cuda.device_count())
for device in range(torch.cuda.device_count()):
    print("cuda device", device, torch.cuda.get_device_name(device))
    x = torch.arange(256, dtype=torch.float32).reshape(16, 16) / 256
    actual = x.to(f"cuda:{device}") @ x.to(f"cuda:{device}")
    torch.testing.assert_close(actual.cpu(), x @ x)
    print("cuda matmul verified", device, float(actual.sum()))
import comfyui_manager
import comfy_angle
import git
print("Manager, comfy_angle, GitPython imports ok")
PY
'

echo "== tool availability =="
"${RUN[@]}" --command=sh "$APP_ID" -c 'git --version && comfyui-pip --version && comfyui-uv --version'

echo "== fresh updater settings =="
"${RUN[@]}" --command=comfyui-update "$APP_ID" status

echo "== Triton CUDA JIT test (fresh profile cache) =="
"${RUN[@]}" --filesystem="$PWD:ro" --env=CC=/app/bin/comfyui-flatpak-cc --command=sh "$APP_ID" -c '
export PYTHONUSERBASE="$XDG_DATA_HOME/python-profiles/$COMFYUI_FLATPAK_PROFILE"
export TRITON_CACHE_DIR="$XDG_CACHE_HOME/ComfyUI-profiles/$COMFYUI_FLATPAK_PROFILE/triton"
export ZIG_GLOBAL_CACHE_DIR="$XDG_CACHE_HOME/ComfyUI-profiles/$COMFYUI_FLATPAK_PROFILE/zig"
exec python3 "$1"
' sh "$PWD/scripts/triton-smoke-test.py"

echo "== Native kitchen CUDA and aimdo VRAM tests =="
"${RUN[@]}" --filesystem="$PWD:ro" --command=sh "$APP_ID" -c '
export PYTHONUSERBASE="$XDG_DATA_HOME/python-profiles/$COMFYUI_FLATPAK_PROFILE"
exec python3 "$1"
' sh "$PWD/scripts/native-backends-smoke-test.py"

echo "== quick ComfyUI CPU test =="
"${RUN[@]}" "$APP_ID" --cpu --quick-test-for-ci

echo "For HTTP/API/image-graph testing, start this profile on an unused port:"
echo "flatpak run --env=COMFYUI_FLATPAK_BUNDLED=1 $APP_ID --profile $PROFILE --port 8189"
echo "python3 scripts/api-smoke-test.py --url http://127.0.0.1:8189"
