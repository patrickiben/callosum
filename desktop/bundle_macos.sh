#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
export PATH="$HOME/.cargo/bin:$PATH"

cd "$HERE"
echo "==> Building optimized native macOS release binary (opt-level=3, thin-LTO)..."
cargo build --release

BIN="$HERE/target/release/callosum-research-desktop"
APP_NAME="Callosum Research.app"
# Default to ~/Applications so macOS iCloud FileProvider on ~/Documents never injects FinderInfo detritus
OUT_BASE="${CALLOSUM_APP_OUT_DIR:-$HOME/Applications}"
mkdir -p "$OUT_BASE"
APP_DIR="$OUT_BASE/$APP_NAME"
CONTENTS="$APP_DIR/Contents"
MACOS_DIR="$CONTENTS/MacOS"
RES_DIR="$CONTENTS/Resources"

rm -rf "$APP_DIR" "$HERE/dist" "$HERE/dist.nosync"
mkdir -p "$MACOS_DIR" "$RES_DIR" "$HERE/dist"
ln -sfn "$APP_DIR" "$HERE/dist/$APP_NAME"

cp "$BIN" "$MACOS_DIR/callosum-research-desktop"
chmod 0755 "$MACOS_DIR/callosum-research-desktop"

# Generate native macOS AppIcon.icns from research_app/page/icon.svg if iconutil & qlmanage/sips are available
ICON_SVG="$REPO/research_app/page/icon.svg"
TMP_ICON_WORK="$(mktemp -d "${TMPDIR:-/tmp}/callosum-icon.XXXXXX")"
cleanup_icon() { rm -rf "$TMP_ICON_WORK"; }
trap cleanup_icon EXIT

HAS_ICNS=0
if command -v qlmanage >/dev/null 2>&1 && command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  if qlmanage -t -s 1024 -o "$TMP_ICON_WORK" "$ICON_SVG" >/dev/null 2>&1; then
    BASE_PNG="$TMP_ICON_WORK/$(basename "$ICON_SVG").png"
    if [ -f "$BASE_PNG" ]; then
      ICONSET="$TMP_ICON_WORK/AppIcon.iconset"
      mkdir -p "$ICONSET"
      for sz in 16 32 128 256 512; do
        sz2=$((sz * 2))
        sips -z "$sz" "$sz" "$BASE_PNG" --out "$ICONSET/icon_${sz}x${sz}.png" >/dev/null 2>&1
        sips -z "$sz2" "$sz2" "$BASE_PNG" --out "$ICONSET/icon_${sz}x${sz}@2x.png" >/dev/null 2>&1
      done
      if iconutil -c icns "$ICONSET" -o "$RES_DIR/AppIcon.icns" >/dev/null 2>&1; then
        HAS_ICNS=1
      fi
    fi
  fi
fi

ICON_PLIST_ENTRY=""
if [ "$HAS_ICNS" -eq 1 ]; then
  ICON_PLIST_ENTRY="  <key>CFBundleIconFile</key>
  <string>AppIcon</string>"
fi

cat > "$CONTENTS/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>Callosum Research</string>
  <key>CFBundleDisplayName</key>
  <string>Callosum · Research</string>
  <key>CFBundleIdentifier</key>
  <string>io.github.patrickiben.callosum-research</string>
  <key>CFBundleVersion</key>
  <string>1.2.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.2.0</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleExecutable</key>
  <string>callosum-research-desktop</string>
${ICON_PLIST_ENTRY}
  <key>LSMinimumSystemVersion</key>
  <string>12.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSRequiresAquaSystemAppearance</key>
  <false/>
  <key>NSSupportsAutomaticGraphicsSwitching</key>
  <true/>
</dict>
</plist>
EOF

echo "==> Clearing xattrs & ad-hoc signing macOS .app bundle for Apple Silicon Gatekeeper..."
/usr/bin/xattr -cr "$APP_DIR"
/usr/bin/codesign --force --deep --sign - "$APP_DIR"
/usr/bin/codesign --verify --deep --strict "$APP_DIR"

BIN_SIZE="$(ls -lh "$MACOS_DIR/callosum-research-desktop" | awk '{print $5}')"
echo "==> Packaged successfully:"
echo "    Installed : $APP_DIR"
echo "    Symlink   : $HERE/dist/$APP_NAME"
echo "    Binary    : $MACOS_DIR/callosum-research-desktop ($BIN_SIZE)"
echo "    Icon      : $([ "$HAS_ICNS" -eq 1 ] && echo 'AppIcon.icns generated' || echo 'System default')"
