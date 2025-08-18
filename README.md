# EdgeView Migration Tool

![Build Status](https://github.com/ZellaTech/EdgeView-Migration-Tool/workflows/Build%20EdgeView%20Migration%20Tool/badge.svg)
![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Version](https://img.shields.io/badge/version-1.0.1-green.svg)

A professional desktop application for migrating EdgeMarc devices between EdgeView platforms.

## ⚠️ IMPORTANT DISCLAIMER

**THIS SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED. THE AUTHORS AND CONTRIBUTORS ARE NOT LIABLE FOR ANY DAMAGE, DATA LOSS, SERVICE INTERRUPTION, OR ANY OTHER ISSUES THAT MAY ARISE FROM THE USE OF THIS SOFTWARE.**

**By using this tool, you acknowledge that:**
- This software may contain bugs and should be thoroughly tested before use in production
- You are solely responsible for any changes made to your devices and systems
- Device migrations may cause temporary service interruptions
- You should have proper backups before performing any migrations
- The authors assume no responsibility for any issues arising from the use of this tool

## Overview

The EdgeView Migration Tool automates the process of migrating EdgeMarc devices from one EdgeView platform to another. It provides a user-friendly interface for managing device migrations, handling SSH connections, and API communications with both source and target platforms.

## Features

- **Bulk Device Migration**: Migrate multiple devices simultaneously (up to 10 concurrent)
- **Collection Management**: Create and copy collection hierarchies between platforms
- **Safety Mechanisms**: Multiple confirmation steps to prevent accidental changes
- **SSH Management**: Automatic SSH enablement and trusted host configuration
- **Real-time Progress**: Live status updates for each device migration
- **Results Export**: Export migration results to CSV format
- **Error Recovery**: Comprehensive error handling with retry logic

## System Requirements

- **Operating System**: Windows 10+, macOS 10.13+, or Linux (Ubuntu 20.04+)
- **Python**: 3.8 or higher (if running from source)
- **Network**: Access to both source and target EdgeView platforms
- **Permissions**: Valid API credentials and SSH access to devices

## Installation

### Option 1: Download Pre-built Executable (Recommended)

Download the latest release for your platform from the [Releases page](https://github.com/ZellaTech/EdgeView-Migration-Tool/releases).

- **Windows**: Download and run `EdgeView-Migration-Tool.exe`
- **macOS**: Download and open `EdgeView-Migration-Tool.app`
- **Linux**: Download and run `EdgeView-Migration-Tool`

### Option 2: Run from Source

1. Clone the repository:
```bash
git clone https://github.com/ZellaTech/EdgeView-Migration-Tool.git
cd EdgeView-Migration-Tool
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Run the application:
```bash
python3 EdgeViewMigrationQt.py
# or
python3 run.py
```

### Option 3: Build from Source

#### Windows:
```batch
build_windows.bat
```

#### macOS:
```bash
./build_mac.sh
```

#### Linux:
```bash
pyinstaller EdgeViewMigration.spec
```

## Usage Guide

### 1. Initial Setup

1. Launch the application
2. Accept the terms and disclaimer
3. Configure your API settings:
   - Enter source EdgeView hostname
   - Enter source API key
   - Enter target EdgeView hostname  
   - Enter target API key
4. Test both connections to verify credentials

### 2. Collection Management

Before migrating devices, ensure proper collection structure:

1. **Fetch Collections**: Load existing collections from both platforms
2. **Create Collections**: Add new collections to the target platform as needed
3. **Copy Hierarchy**: Duplicate collection structures from source to target

### 3. Device Migration

1. **Fetch Devices**: Load online devices from the source platform
2. **Select Devices**: Choose which devices to migrate
3. **Configure SSH**: 
   - Option A: Use same credentials for all devices
   - Option B: Enter credentials per device
4. **Review Agreements**: Read and accept all 5 safety agreements
5. **Start Migration**: Begin the migration process
6. **Monitor Progress**: Watch real-time status updates
7. **Export Results**: Save migration results to CSV

## Migration Process Details

For each selected device, the tool performs these steps:

1. Retrieves current device properties and configuration
2. Enables SSH on WAN if not already enabled
3. Updates trusted hosts list if required
4. Establishes SSH connection to the device
5. Removes source platform configuration
6. Deletes device from source EdgeView
7. Updates device with target platform settings
8. Verifies device appears on target platform
9. Restores original security settings

## Known Limitations

- Maximum 10 simultaneous device migrations
- Devices must be online to migrate
- SSH access required for all devices
- Temporary service interruption during migration
- Auto-provision must be configured on target platform

## Contributing

We welcome contributions! This project is open source and community-driven.

### How to Contribute

1. **Fork the Repository**: Click the "Fork" button at the top of this page
2. **Create a Branch**: `git checkout -b feature/your-feature-name`
3. **Make Changes**: Implement your feature or bug fix
4. **Test Thoroughly**: Ensure your changes work correctly
5. **Commit Changes**: `git commit -m "Add your descriptive commit message"`
6. **Push to Branch**: `git push origin feature/your-feature-name`
7. **Open Pull Request**: Submit a PR with a clear description of changes

### Reporting Issues

Found a bug or have a suggestion? Please [open an issue](https://github.com/ZellaTech/EdgeView-Migration-Tool/issues) with:
- Clear description of the problem
- Steps to reproduce
- Expected vs actual behavior
- System information (OS, Python version)
- Any relevant error messages

### Development Setup

```bash
# Clone your fork
git clone https://github.com/YOUR_USERNAME/EdgeView-Migration-Tool.git
cd EdgeView-Migration-Tool

# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run the application
python3 EdgeViewMigrationQt.py
```

## Project Structure

```
EdgeView-Migration-Tool/
├── EdgeViewMigrationQt.py     # Main application
├── requirements.txt           # Python dependencies
├── EdgeViewMigration.spec     # PyInstaller configuration
├── build_mac.sh              # macOS build script
├── build_windows.bat         # Windows build script
├── run.py                    # Simple launcher
├── LICENSE                   # MIT License
├── README.md                 # This file
├── .gitignore               # Git ignore rules
├── .github/
│   └── workflows/
│       └── build.yml        # GitHub Actions CI/CD
└── assets/
    └── README.md            # Assets documentation
```

## Automated Builds

This project uses GitHub Actions for continuous integration and automated builds. Every push to the main branch and every pull request triggers automated builds for Windows, macOS, and Linux platforms.

### Build Status

Builds are automatically created when:
- Code is pushed to the main branch
- Pull requests are opened
- New version tags are created (e.g., v1.0.1)

Tagged releases automatically create GitHub releases with built executables for all platforms.

## Security Considerations

- API keys are never stored in plain text
- SSH credentials are not persisted between sessions
- All communications use HTTPS/SSH protocols
- Trusted host validation prevents unauthorized access
- Original device security settings are restored after migration

## Support

For issues, questions, or contributions:

1. Check the [Issues page](https://github.com/ZellaTech/EdgeView-Migration-Tool/issues) for existing reports
2. Review closed issues for solutions
3. Open a new issue if needed
4. Consider contributing a fix via pull request

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Acknowledgments

- Built with PyQt5 for cross-platform compatibility
- Uses Paramiko for SSH connections
- Leverages EdgeView REST API for device management

## Version History

- **v1.0.0** (Current) - Initial public release
  - Full device migration functionality
  - Collection management features
  - Safety mechanisms and confirmations
  - CSV export capability

## Legal Notice

EdgeMarc and EdgeView are trademarks of their respective owners. This tool is independently developed and not officially affiliated with or endorsed by the trademark holders.

---

**Remember**: Always test migrations in a non-production environment first. The authors and contributors assume no responsibility for any issues that may arise from using this tool. Use at your own risk.