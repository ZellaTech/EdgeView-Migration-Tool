#!/bin/bash

# Build script for macOS
echo "Building EdgeView Migration Tool for macOS..."

# Clean previous builds
rm -rf build dist

# Create the app bundle (onedir mode for macOS)
pyinstaller --onedir \
    --windowed \
    --name "EdgeView Migration Tool" \
    --osx-bundle-identifier com.zellatech.edgeview-migration \
    --add-data "assets:assets" \
    EdgeViewMigrationQt.py

# Note: Icon will be added when assets/icon.icns is available
# --icon assets/icon.icns \

# Create DMG if app was built successfully
if [ -d "dist/EdgeView Migration Tool.app" ]; then
    echo "Creating DMG installer..."
    mkdir -p dist/dmg
    cp -r "dist/EdgeView Migration Tool.app" dist/dmg/
    
    # Create a simple DMG
    hdiutil create -volname "EdgeView Migration Tool" \
        -srcfolder dist/dmg \
        -ov -format UDZO \
        "dist/EdgeView-Migration-Tool-macOS.dmg"
    
    echo "Build complete! Output: dist/EdgeView-Migration-Tool-macOS.dmg"
else
    echo "Build failed - app bundle not created"
fi