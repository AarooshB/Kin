#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p Kin.app/Contents/MacOS .runtime/ModuleCache
cat > Kin.app/Contents/Info.plist <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>local.kin.familycall</string>
<key>CFBundleExecutable</key><string>Kin</string>
<key>CFBundleName</key><string>Kin</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>LSUIElement</key><true/>
</dict></plist>
PLIST
swiftc -module-cache-path "$PWD/.runtime/ModuleCache" scripts/Kin.swift -o Kin.app/Contents/MacOS/Kin
codesign --force --sign - Kin.app
codesign --verify Kin.app
