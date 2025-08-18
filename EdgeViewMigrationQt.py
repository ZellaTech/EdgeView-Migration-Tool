#!/usr/bin/env python3
"""
EdgeView Migration Tool - PyQt5 Desktop Application
Professional tool for migrating EdgeMarc devices between EdgeView platforms
"""

import sys
import os
import json
import time
import threading
import ipaddress
import requests
import paramiko
from datetime import datetime
from urllib.parse import quote
from typing import Dict, List, Optional, Tuple, Any
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from pathlib import Path

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QTextEdit, QTableWidget, QTableWidgetItem,
    QCheckBox, QProgressBar, QTabWidget, QGroupBox, QMessageBox,
    QFileDialog, QHeaderView, QGridLayout, QSpinBox, QComboBox,
    QTreeWidget, QTreeWidgetItem, QSplitter, QDialog, QDialogButtonBox,
    QScrollArea, QFrame, QRadioButton, QButtonGroup
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer, QSettings
from PyQt5.QtGui import QFont, QPalette, QColor, QIcon, QPixmap


class SSHManager:
    """Manages SSH connections with retry logic"""
    
    def __init__(self, host, username, password):
        self.host = host
        self.username = username
        self.password = password
        self.client = None
    
    def connect_with_retry(self, max_retries=6, delay=10):
        """Connect to SSH with retry logic"""
        for attempt in range(max_retries):
            try:
                self.client = paramiko.SSHClient()
                self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                self.client.connect(
                    hostname=self.host,
                    username=self.username,
                    password=self.password,
                    timeout=30,
                    look_for_keys=False,
                    allow_agent=False
                )
                return True
            except Exception as e:
                if attempt < max_retries - 1:
                    time.sleep(delay)
                else:
                    return False
        return False
    
    def execute_command(self, command, timeout=30):
        """Execute SSH command and return output"""
        if not self.client:
            return None
        
        try:
            stdin, stdout, stderr = self.client.exec_command(command, timeout=timeout)
            output = stdout.read().decode('utf-8').strip()
            error = stderr.read().decode('utf-8').strip()
            
            if error and not output:
                return None
            
            return output
        except Exception as e:
            # Try to reconnect once if connection was lost
            if "SSH session not active" in str(e) or "Socket is closed" in str(e):
                if self.connect_with_retry(max_retries=2, delay=5):
                    try:
                        stdin, stdout, stderr = self.client.exec_command(command, timeout=timeout)
                        return stdout.read().decode('utf-8').strip()
                    except:
                        pass
            return None
    
    def disconnect(self):
        """Close SSH connection"""
        if self.client:
            try:
                self.client.close()
            except:
                pass
            self.client = None


class APIWorker(QThread):
    """Worker thread for API operations"""
    progress = pyqtSignal(str)
    finished = pyqtSignal(bool, str)
    devices_fetched = pyqtSignal(list)
    collections_fetched = pyqtSignal(list)
    collection_created = pyqtSignal(bool, str)
    
    def __init__(self, operation, config):
        super().__init__()
        self.operation = operation
        self.config = config
        
    def run(self):
        try:
            if self.operation == "test_source":
                self.test_connection(self.config['host'], self.config['api_key'], "Source")
            elif self.operation == "test_target":
                self.test_connection(self.config['host'], self.config['api_key'], "Target")
            elif self.operation == "fetch_devices":
                self.fetch_devices()
            elif self.operation == "fetch_collections":
                self.fetch_collections()
            elif self.operation == "create_collection":
                self.create_collection()
        except Exception as e:
            self.finished.emit(False, str(e))
    
    def test_connection(self, host, api_key, label):
        """Test API connection"""
        self.progress.emit(f"Testing {label} API connection...")
        try:
            url = f"https://{host}/evapi/v1/collection?pageSize=1"
            headers = {
                "accept": "application/json",
                "Authorization": f"Bearer {api_key}"
            }
            response = requests.get(url, headers=headers, timeout=10)
            
            if response.status_code == 200:
                self.finished.emit(True, f"{label} API connection successful")
            else:
                self.finished.emit(False, f"{label} API connection failed (HTTP {response.status_code})")
        except Exception as e:
            self.finished.emit(False, f"{label} API connection error: {str(e)}")
    
    def fetch_devices(self):
        """Fetch devices from API - first get MACs, then get details for each"""
        self.progress.emit("Fetching device list...")
        device_macs = []
        devices = []
        next_page_token = None
        
        try:
            # Step 1: Get all device MACs
            while True:
                url = f"https://{self.config['host']}/evapi/v1/device?pageSize=100"
                if next_page_token:
                    url += f"&pageToken={next_page_token}"
                else:
                    url += "&pageToken=null"
                
                headers = {
                    "accept": "application/json",
                    "Authorization": f"Bearer {self.config['api_key']}"
                }
                
                response = requests.get(url, headers=headers, timeout=10)
                response.raise_for_status()
                
                data = response.json()
                # Response format: {"devices": ["mac1", "mac2", ...], "nextPageToken": null}
                page_devices = data.get("devices", [])
                device_macs.extend(page_devices)
                
                next_page_token = data.get("nextPageToken")
                if not next_page_token:
                    break
            
            self.progress.emit(f"Found {len(device_macs)} devices, getting details...")
            
            # Step 2: Get details for each device
            online_count = 0
            for idx, mac in enumerate(device_macs):
                if idx % 10 == 0:
                    self.progress.emit(f"Checking device {idx + 1} of {len(device_macs)}...")
                
                try:
                    # Get individual device details
                    encoded_mac = quote(mac, safe='')
                    url = f"https://{self.config['host']}/evapi/v1/device/{encoded_mac}"
                    
                    response = requests.get(url, headers=headers, timeout=10)
                    if response.status_code == 200:
                        device_data = response.json()
                        
                        # Check if device is online (Connected status)
                        if device_data.get("status") == "Connected":
                            # Build full collection path if needed
                            collection_path = device_data.get("collectionPath", "")
                            collection_name = device_data.get("collectionName", "")
                            
                            # If we have both path and name, combine them
                            if collection_path and collection_name and not collection_path.endswith(collection_name):
                                full_collection = f"{collection_path}:{collection_name}"
                            else:
                                full_collection = collection_path or collection_name
                            
                            devices.append({
                                "mac": device_data.get("device", mac),
                                "model": device_data.get("model", "Unknown"),
                                "firmware": device_data.get("firmware", "Unknown"),
                                "collection": full_collection,
                                "last_contact": device_data.get("lastContact", "")
                            })
                            online_count += 1
                            
                except Exception as e:
                    continue
            
            self.devices_fetched.emit(devices)
            self.finished.emit(True, f"Found {online_count} online devices out of {len(device_macs)} total")
            
        except Exception as e:
            self.finished.emit(False, f"Failed to fetch devices: {str(e)}")
    
    def fetch_collections(self):
        """Fetch collections from API"""
        self.progress.emit("Fetching collections...")
        collections = []
        next_page_token = None
        
        try:
            while True:
                url = f"https://{self.config['host']}/evapi/v1/collection?pageSize=100"
                if next_page_token:
                    url += f"&pageToken={next_page_token}"
                
                headers = {
                    "accept": "application/json",
                    "Authorization": f"Bearer {self.config['api_key']}"
                }
                
                response = requests.get(url, headers=headers, timeout=10)
                response.raise_for_status()
                
                data = response.json()
                
                # Try different possible response structures
                if "collections" in data:
                    page_collections = data.get("collections", [])
                elif "collectionPaths" in data:
                    # This is what EdgeView actually returns - list of path strings
                    page_collections = data.get("collectionPaths", [])
                elif "collection" in data:
                    page_collections = data.get("collection", [])
                elif "items" in data:
                    page_collections = data.get("items", [])
                elif isinstance(data, list):
                    page_collections = data
                else:
                    # If data has other keys, it might be the collections are at root level
                    # Try to extract collection-like items
                    page_collections = []
                    for key, value in data.items():
                        if key not in ['nextPageToken', 'pageToken', 'totalCount', 'pageSize']:
                            if isinstance(value, list):
                                page_collections = value
                                break
                
                if page_collections:
                    collections.extend(page_collections)
                
                next_page_token = data.get("nextPageToken")
                if not next_page_token:
                    break
            
            # If no collections found, it's okay - just emit empty list
            
            self.collections_fetched.emit(collections)
            self.finished.emit(True, f"Found {len(collections)} collections")
            
        except Exception as e:
            self.finished.emit(False, f"Failed to fetch collections: {str(e)}")
    
    def create_collection(self):
        """Create a new collection via API"""
        self.progress.emit("Creating collection...")
        
        try:
            host = self.config['host']
            api_key = self.config['api_key']
            parent_path = self.config.get('parent_path', '')
            collection_name = self.config['collection_name']
            
            # Build the API URL
            if parent_path:
                encoded_parent = quote(parent_path, safe='')
            else:
                encoded_parent = ""  # Empty for root level
            
            encoded_name = quote(collection_name, safe='')
            
            # Try different URL patterns based on whether parent exists
            if encoded_parent:
                url = f"https://{host}/evapi/v1/collection/{encoded_parent}/{encoded_name}"
            else:
                # For root level, might just be /collection/{name}
                url = f"https://{host}/evapi/v1/collection/{encoded_name}"
            
            headers = {
                "accept": "application/json",
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            
            # Request body - path should be the parent path only
            body = {
                "name": collection_name,
                "path": parent_path  # Parent path only, not including new collection name
            }
            
            
            response = requests.post(url, headers=headers, json=body, timeout=10)
            
            if response.status_code == 200:
                self.collection_created.emit(True, f"Collection '{collection_name}' created successfully")
                self.finished.emit(True, "Collection created")
            else:
                error_msg = f"HTTP {response.status_code}"
                try:
                    error_data = response.json()
                    if 'message' in error_data:
                        error_msg = error_data['message']
                    elif 'error' in error_data:
                        error_msg = error_data['error']
                except:
                    if response.text:
                        error_msg += f": {response.text[:200]}"
                
                self.collection_created.emit(False, error_msg)
                self.finished.emit(False, f"Failed to create collection: {error_msg}")
                
        except Exception as e:
            self.collection_created.emit(False, str(e))
            self.finished.emit(False, f"Failed to create collection: {str(e)}")


class MigrationWorker(QThread):
    """Worker thread for device migration"""
    progress = pyqtSignal(int, int)  # current, total
    device_status = pyqtSignal(str, str, str)  # mac, status, message
    stats_update = pyqtSignal(dict)  # stats dictionary
    request_credentials = pyqtSignal(str)  # Request credentials for device MAC
    finished = pyqtSignal()
    
    def __init__(self, devices, config):
        super().__init__()
        self.devices = devices
        self.config = config
        self.stats = {
            "running": 0,
            "remaining": len(devices),
            "success": 0,
            "failed": 0,
            "warning": 0
        }
        self.stop_requested = False
        self.current_credentials = None
        self.credentials_received = threading.Event()
        
    def run(self):
        """Run migration process"""
        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = []
            
            for device in self.devices:
                if self.stop_requested:
                    break
                    
                future = executor.submit(self.migrate_device, device)
                futures.append((device, future))
                
                self.stats["running"] = min(self.stats["running"] + 1, 10)
                self.stats["remaining"] -= 1
                self.stats_update.emit(self.stats.copy())
            
            completed = 0
            for device, future in futures:
                if self.stop_requested:
                    future.cancel()
                    continue
                    
                try:
                    result = future.result(timeout=300)  # 5 minute timeout per device
                    
                    if result['status'] == 'success':
                        self.stats["success"] += 1
                        self.device_status.emit(device['mac'], 'success', result['message'])
                    elif result['status'] == 'warning':
                        self.stats["warning"] += 1
                        self.device_status.emit(device['mac'], 'warning', result['message'])
                    else:
                        self.stats["failed"] += 1
                        self.device_status.emit(device['mac'], 'failed', result['message'])
                        
                except Exception as e:
                    self.stats["failed"] += 1
                    self.device_status.emit(device['mac'], 'failed', str(e))
                
                self.stats["running"] = max(self.stats["running"] - 1, 0)
                completed += 1
                self.progress.emit(completed, len(self.devices))
                self.stats_update.emit(self.stats.copy())
        
        self.finished.emit()
    
    def migrate_device(self, device):
        """Migrate a single device - complete implementation"""
        mac = device['mac']
        dry_run = self.config.get('dry_run', False)
        
        
        if dry_run:
            self.device_status.emit(mac, 'info', '[DRY RUN] Starting test migration...')
        
        try:
            # Step 1: Get device properties from source
            self.device_status.emit(mac, 'info', 'Getting device properties...')
            properties = self.get_device_properties(mac, self.config['source_host'], self.config['source_api_key'])
            
            if not properties:
                return {'status': 'failed', 'message': 'Failed to get device properties'}
            
            # Store original settings (properties use "true"/"false" strings)
            # Public IP MUST come from properties per spec: network:wan:default_address
            public_ip_raw = properties.get('network:wan:default_address', '')
            
            # Extract just the IP address if it contains additional data (like "IP, subnet")
            if public_ip_raw and ',' in public_ip_raw:
                public_ip = public_ip_raw.split(',')[0].strip()
            else:
                public_ip = public_ip_raw.strip()
            
            original_settings = {
                'ssh_wan_enabled': properties.get('management:ssh:wan:enable', 'false'),
                'trusted_hosts_enabled': properties.get('security:trusted_hosts:enable', 'false'),
                'trusted_hosts_ips': properties.get('security:trusted_hosts:ip_address', ''),
                'public_ip': public_ip
            }
            
            
            if not original_settings['public_ip']:
                return {'status': 'failed', 'message': 'Device has no public IP address (network:wan:default_address) - cannot connect via SSH'}
            
            # Step 2: Enable SSH and update trusted hosts if needed
            ssh_modified = False
            
            # Only need to check/update if SSH is disabled OR if trusted hosts is enabled
            if original_settings['ssh_wan_enabled'] != 'true' or original_settings['trusted_hosts_enabled'] == 'true':
                self.device_status.emit(mac, 'info', 'Configuring SSH access...')
                
                updates = []
                if original_settings['ssh_wan_enabled'] != 'true':
                    updates.append({'property': 'management:ssh:wan:enable', 'value': 'true'})
                    ssh_modified = True
                
                # Check if user's IP needs to be added to trusted hosts
                if original_settings['trusted_hosts_enabled'] == 'true':
                    user_ip = self.get_public_ip()
                    
                    if user_ip and not self.ip_in_trusted_range(user_ip, original_settings['trusted_hosts_ips']):
                        new_ips = original_settings['trusted_hosts_ips']
                        if new_ips:
                            new_ips = f"{user_ip}/32,{new_ips}"  # Add to front of list per spec
                        else:
                            new_ips = f"{user_ip}/32"
                        # Per spec: must include enable even if already enabled when updating IP list
                        updates.append({'property': 'security:trusted_hosts:enable', 'value': 'true'})
                        updates.append({'property': 'security:trusted_hosts:ip_address', 'value': new_ips})
                        ssh_modified = True
                
                if updates:
                    if dry_run:
                        self.device_status.emit(mac, 'info', f'[DRY RUN] Would update properties: {updates}')
                        # In dry run, we don't actually make changes, so skip verification
                    else:
                        if not self.update_device_properties(mac, updates, self.config['source_host'], self.config['source_api_key']):
                            return {'status': 'failed', 'message': 'Failed to enable SSH access'}
                        
                        # Wait for settings to apply
                        time.sleep(10)
                        
                        # Verify settings were applied
                        if not self.verify_property_changes(mac, updates, self.config['source_host'], self.config['source_api_key']):
                            return {'status': 'failed', 'message': 'SSH settings not applied after 10 retries'}
            
            # Step 3: Get SSH credentials
            if self.config.get('ssh_ask_each'):
                self.device_status.emit(mac, 'info', 'Waiting for SSH credentials...')
                self.request_credentials.emit(mac)
                if not self.credentials_received.wait(timeout=60):
                    return {'status': 'failed', 'message': 'SSH credentials not provided within 60 seconds'}
                ssh_username = self.current_credentials.get('username')
                ssh_password = self.current_credentials.get('password')
                self.credentials_received.clear()
            else:
                ssh_username = self.config.get('ssh_username')
                ssh_password = self.config.get('ssh_password')
            
            if not ssh_username or not ssh_password:
                return {'status': 'failed', 'message': 'SSH credentials missing - please enter username and password'}
            
            # Step 4: SSH to device and execute migration commands
            self.device_status.emit(mac, 'info', 'Connecting via SSH...')
            ssh_manager = SSHManager(original_settings['public_ip'], ssh_username, ssh_password)
            
            if not ssh_manager.connect_with_retry():
                return {'status': 'failed', 'message': 'Failed to establish SSH connection after 6 retries'}
            
            try:
                # Get current EdgeView configuration
                self.device_status.emit(mac, 'info', 'Reading EdgeView configuration...')
                output = ssh_manager.execute_command('cat /etc/config/evagent-dns.json')
                
                if output:
                    try:
                        current_config = json.loads(output)
                        original_collection = current_config.get('collectionid', '')
                    except:
                        original_collection = ''
                
                # Remove old configuration
                if dry_run:
                    self.device_status.emit(mac, 'info', '[DRY RUN] Would remove /etc/config/evagent-dns.json')
                else:
                    self.device_status.emit(mac, 'info', 'Removing old configuration...')
                    ssh_manager.execute_command('rm /etc/config/evagent-dns.json')
                
                # Update EdgeView host
                if dry_run:
                    self.device_status.emit(mac, 'info', '[DRY RUN] Would update EDGEVIEW_HOST to c2ehe1.cloud2edge.rbbn.com')
                else:
                    self.device_status.emit(mac, 'info', 'Updating EdgeView host...')
                    ssh_manager.execute_command('sed -i \'s/^EDGEVIEW_HOST=.*/EDGEVIEW_HOST="c2ehe1.cloud2edge.rbbn.com"/\' /etc/config/evagent.conf')
                
            finally:
                ssh_manager.disconnect()
            
            # Step 5: Delete device from source platform
            if dry_run:
                self.device_status.emit(mac, 'info', '[DRY RUN] Would delete device from source platform')
            else:
                self.device_status.emit(mac, 'info', 'Removing from source platform...')
                if not self.delete_device_from_source(mac):
                    return {'status': 'warning', 'message': 'Device migrated but failed to delete from source'}
            
            # Step 6: Wait for device to appear on target platform
            self.device_status.emit(mac, 'info', 'Waiting for device on target platform...')
            time.sleep(10)
            
            device_appeared = False
            for retry in range(5):
                if self.check_device_on_target(mac):
                    device_appeared = True
                    break
                time.sleep(10)
            
            if not device_appeared:
                # Try to reconnect SSH and check if collection ID changed
                self.device_status.emit(mac, 'info', 'Device not appearing, checking SSH...')
                ssh_manager = SSHManager(original_settings['public_ip'], ssh_username, ssh_password)
                
                if ssh_manager.connect_with_retry(max_retries=3):
                    try:
                        output = ssh_manager.execute_command('cat /etc/config/evagent-dns.json')
                        if output:
                            try:
                                new_config = json.loads(output)
                                if new_config.get('collectionid') != original_collection:
                                    device_appeared = True
                            except:
                                pass
                    finally:
                        ssh_manager.disconnect()
                
                if not device_appeared:
                    return {'status': 'warning', 'message': 'Device migrated but not confirmed on target'}
            
            # Step 7: Restore original SSH settings on target if modified
            if ssh_modified and device_appeared:
                self.device_status.emit(mac, 'info', 'Restoring original settings...')
                restore_updates = []
                
                if original_settings['ssh_wan_enabled'] != 'true':
                    restore_updates.append({'property': 'management:ssh:wan:enable', 'value': original_settings['ssh_wan_enabled']})
                
                if original_settings['trusted_hosts_ips'] != properties.get('security:trusted_hosts:ip_address', ''):
                    restore_updates.append({'property': 'security:trusted_hosts:ip_address', 'value': original_settings['trusted_hosts_ips']})
                
                if restore_updates:
                    if not self.update_device_properties(mac, restore_updates, self.config['target_host'], self.config['target_api_key']):
                        return {'status': 'warning', 'message': 'Device migrated but failed to restore original settings'}
            
            if dry_run:
                return {'status': 'success', 'message': '[DRY RUN] Test migration completed - no changes made'}
            else:
                return {'status': 'success', 'message': 'Migration completed successfully'}
            
        except Exception as e:
            return {'status': 'failed', 'message': f'Migration error: {str(e)}'}
    
    def set_credentials(self, username, password):
        """Set credentials received from main thread"""
        self.current_credentials = {'username': username, 'password': password}
        self.credentials_received.set()
    
    def stop(self):
        """Stop migration process"""
        self.stop_requested = True
    
    def get_device_properties(self, mac, host, api_key):
        """Get device properties from API"""
        try:
            encoded_mac = quote(mac, safe='')
            url = f"https://{host}/evapi/v1/device/{encoded_mac}/property"
            headers = {
                "accept": "application/json",
                "Authorization": f"Bearer {api_key}"
            }
            
            response = requests.get(url, headers=headers, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                
                # Parse properties into dictionary
                properties = {}
                
                # Check different possible response formats
                if 'properties' in data:
                    for prop in data['properties']:
                        # Handle both 'property' and 'key' field names
                        prop_name = prop.get('property') or prop.get('key')
                        prop_value = prop.get('value')
                        if prop_name and prop_value is not None:
                            properties[prop_name] = prop_value
                elif 'propData' in data:
                    # Handle propData format
                    try:
                        prop_data = json.loads(data['propData'])
                        if 'properties' in prop_data:
                            for prop in prop_data['properties']:
                                prop_name = prop.get('property') or prop.get('key')
                                prop_value = prop.get('value')
                                if prop_name and prop_value is not None:
                                    properties[prop_name] = prop_value
                    except:
                        pass
                elif isinstance(data, list):
                    # Handle list format
                    for prop in data:
                        prop_name = prop.get('property') or prop.get('key')
                        prop_value = prop.get('value')
                        if prop_name and prop_value is not None:
                            properties[prop_name] = prop_value
                
                if len(properties) > 0:
                    # Show a sample of properties for debugging
                    sample = list(properties.items())[:3]
                
                return properties if properties else None
            else:
                return None
        except Exception as e:
            return None
    
    def update_device_properties(self, mac, updates, host, api_key):
        """Update device properties via API"""
        try:
            encoded_mac = quote(mac, safe='')
            url = f"https://{host}/evapi/v1/device/{encoded_mac}/property"
            
            # Format properties for API - use "key" not "property" per spec
            properties_list = []
            for update in updates:
                properties_list.append({
                    "key": update['property'],  # API uses "key" field
                    "value": update['value']
                })
            
            body = {
                "propFormat": "json",
                "propData": json.dumps({"properties": properties_list}),
                "configFile": None
            }
            
            
            headers = {
                "accept": "application/json",
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            
            response = requests.put(url, headers=headers, json=body, timeout=10)
            return response.status_code in [200, 201, 204]
            
        except Exception as e:
            return False
    
    def verify_property_changes(self, mac, expected_updates, host, api_key, max_retries=10):
        """Verify that property changes were applied"""
        for retry in range(max_retries):
            time.sleep(10)
            properties = self.get_device_properties(mac, host, api_key)
            
            if properties:
                all_match = True
                for update in expected_updates:
                    actual_value = properties.get(update['property'])
                    expected_value = update['value']
                    
                    if actual_value != expected_value:
                        all_match = False
                        break
                
                if all_match:
                    return True
        
        return False
    
    def get_public_ip(self):
        """Get the user's public IP address"""
        try:
            response = requests.get('https://api.ipify.org', timeout=5)
            return response.text.strip()
        except:
            return None
    
    def ip_in_trusted_range(self, user_ip, trusted_ranges):
        """Check if user IP is in trusted host ranges"""
        try:
            user_ip_obj = ipaddress.ip_address(user_ip)
            
            for range_str in trusted_ranges.split(','):
                try:
                    network = ipaddress.ip_network(range_str.strip(), strict=False)
                    if user_ip_obj in network:
                        return True
                except Exception as e:
                    continue
            
            return False
        except Exception as e:
            pass
        return False
    
    def delete_device_from_source(self, mac):
        """Delete device from source platform"""
        try:
            encoded_mac = quote(mac, safe='')
            url = f"https://{self.config['source_host']}/evapi/v1/device/{encoded_mac}"
            headers = {
                "accept": "application/json",
                "Authorization": f"Bearer {self.config['source_api_key']}"
            }
            
            response = requests.delete(url, headers=headers, timeout=10)
            return response.status_code in [200, 204]
            
        except Exception as e:
            return False
    
    def check_device_on_target(self, mac):
        """Check if device exists on target platform"""
        try:
            encoded_mac = quote(mac, safe='')
            url = f"https://{self.config['target_host']}/evapi/v1/device/{encoded_mac}"
            headers = {
                "accept": "application/json",
                "Authorization": f"Bearer {self.config['target_api_key']}"
            }
            
            response = requests.get(url, headers=headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                # Check if device is connected
                return data.get('status') == 'Connected'
            
        except Exception as e:
            return False


class CopyHierarchyDialog(QDialog):
    """Dialog to copy collection hierarchy"""
    def __init__(self, source_collections, target_collections, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Copy Collection Hierarchy")
        self.setModal(True)
        self.setMinimumWidth(500)
        
        layout = QVBoxLayout()
        
        # Instructions
        instruction_label = QLabel("Copy child collections from source to target")
        instruction_label.setStyleSheet("font-weight: bold; padding: 10px;")
        layout.addWidget(instruction_label)
        
        note_label = QLabel("Note: This copies only the CHILD collections of the selected source,\nnot the source collection itself.")
        note_label.setStyleSheet("color: #666; font-size: 11px; padding: 5px;")
        layout.addWidget(note_label)
        
        # Form layout
        form_layout = QGridLayout()
        
        # Source collection dropdown
        form_layout.addWidget(QLabel("Source Collection to Copy:"), 0, 0)
        self.source_combo = QComboBox()
        
        # Add all source collections, sorted alphabetically
        sorted_source = sorted(source_collections) if source_collections else []
        if not sorted_source:
            self.source_combo.addItem("(No source collections available)", "")
        else:
            for collection_path in sorted_source:
                # Display the path with arrows for better readability
                display_name = collection_path.replace(':', ' → ')
                self.source_combo.addItem(display_name, collection_path)
        
        form_layout.addWidget(self.source_combo, 0, 1)
        
        # Target parent collection dropdown
        form_layout.addWidget(QLabel("Target Parent Collection:"), 1, 0)
        self.target_combo = QComboBox()
        # Note: Root level might not be allowed by the API
        # self.target_combo.addItem("(Root Level - May Not Be Allowed)", "")
        
        # Add all target collections as potential parents, sorted alphabetically
        sorted_target = sorted(target_collections) if target_collections else []
        for collection_path in sorted_target:
            # Display the path with arrows for better readability
            display_name = collection_path.replace(':', ' → ')
            self.target_combo.addItem(display_name, collection_path)
        
        form_layout.addWidget(self.target_combo, 1, 1)
        
        layout.addLayout(form_layout)
        
        # Preview section
        preview_group = QGroupBox("Preview")
        preview_layout = QVBoxLayout()
        self.preview_label = QLabel("Select source and target to see preview")
        self.preview_label.setWordWrap(True)
        preview_layout.addWidget(self.preview_label)
        preview_group.setLayout(preview_layout)
        layout.addWidget(preview_group)
        
        # Update preview when selections change
        self.source_combo.currentIndexChanged.connect(self.update_preview)
        self.target_combo.currentIndexChanged.connect(self.update_preview)
        self.update_preview()
        
        # Buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        
        copy_btn = QPushButton("Copy Hierarchy")
        copy_btn.clicked.connect(self.accept)
        copy_btn.setDefault(True)
        button_layout.addWidget(copy_btn)
        
        layout.addLayout(button_layout)
        self.setLayout(layout)
    
    def update_preview(self):
        """Update the preview based on current selections"""
        source_path = self.source_combo.currentData()
        target_parent = self.target_combo.currentData()
        
        if not source_path or source_path == "":
            self.preview_label.setText("No source collection selected")
            return
        
        # Show what will be copied
        source_name = source_path.split(':')[-1] if ':' in source_path else source_path
        
        if target_parent:
            new_path = f"{target_parent}:{source_name}"
            preview_text = f"Will copy:\n'{source_path}' and all its sub-collections\n\nTo:\n'{new_path}' under '{target_parent}'"
        else:
            preview_text = f"Will copy:\n'{source_path}' and all its sub-collections\n\nTo:\nRoot level as '{source_name}'"
        
        self.preview_label.setText(preview_text)
    
    def get_copy_details(self):
        """Return the source path and target parent path"""
        source_path = self.source_combo.currentData()
        target_parent = self.target_combo.currentData()
        return source_path, target_parent


class CreateCollectionDialog(QDialog):
    """Dialog to create a new collection"""
    def __init__(self, existing_collections, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create Collection")
        self.setModal(True)
        self.setMinimumWidth(400)
        
        layout = QVBoxLayout()
        
        # Instructions
        instruction_label = QLabel("Create a new collection in the target platform")
        instruction_label.setStyleSheet("font-weight: bold; padding: 10px;")
        layout.addWidget(instruction_label)
        
        # Form layout
        form_layout = QGridLayout()
        
        # Parent collection dropdown
        form_layout.addWidget(QLabel("Parent Collection:"), 0, 0)
        self.parent_combo = QComboBox()
        self.parent_combo.addItem("(Root Level)", "")
        
        # Add all existing collections as potential parents, sorted alphabetically
        sorted_collections = sorted(existing_collections)
        for collection_path in sorted_collections:
            # Display the path with indentation for better readability
            display_name = collection_path.replace(':', ' → ')
            self.parent_combo.addItem(display_name, collection_path)
        
        form_layout.addWidget(self.parent_combo, 0, 1)
        
        # Collection name input
        form_layout.addWidget(QLabel("Collection Name:"), 1, 0)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Enter collection name")
        form_layout.addWidget(self.name_input, 1, 1)
        
        layout.addLayout(form_layout)
        
        # Buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        
        create_btn = QPushButton("Create")
        create_btn.clicked.connect(self.accept)
        create_btn.setDefault(True)
        button_layout.addWidget(create_btn)
        
        layout.addLayout(button_layout)
        self.setLayout(layout)
    
    def get_collection_details(self):
        """Return the parent path and collection name"""
        parent_path = self.parent_combo.currentData()
        collection_name = self.name_input.text().strip()
        return parent_path, collection_name


class SSHCredentialsDialog(QDialog):
    """Dialog to prompt for SSH credentials per device"""
    def __init__(self, device_mac, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"SSH Credentials for {device_mac}")
        self.setModal(True)
        self.setMinimumWidth(400)
        
        layout = QVBoxLayout()
        
        # Instructions
        instruction_label = QLabel(f"Enter SSH credentials for device:\n{device_mac}")
        instruction_label.setStyleSheet("font-weight: bold; padding: 10px;")
        layout.addWidget(instruction_label)
        
        # Form layout for credentials
        form_layout = QGridLayout()
        
        form_layout.addWidget(QLabel("Username:"), 0, 0)
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Enter SSH username")
        form_layout.addWidget(self.username_input, 0, 1)
        
        form_layout.addWidget(QLabel("Password:"), 1, 0)
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.setPlaceholderText("Enter SSH password")
        form_layout.addWidget(self.password_input, 1, 1)
        
        layout.addLayout(form_layout)
        
        # Buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        
        ok_btn = QPushButton("OK")
        ok_btn.clicked.connect(self.accept)
        ok_btn.setDefault(True)
        button_layout.addWidget(ok_btn)
        
        layout.addLayout(button_layout)
        self.setLayout(layout)
    
    def get_credentials(self):
        """Return the entered credentials"""
        return self.username_input.text(), self.password_input.text()


class DisclaimerDialog(QDialog):
    """Disclaimer dialog"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Terms and Disclaimer")
        self.setModal(True)
        self.setMinimumWidth(600)
        self.setMinimumHeight(400)
        
        layout = QVBoxLayout()
        
        # Disclaimer text
        disclaimer = QTextEdit()
        disclaimer.setReadOnly(True)
        disclaimer.setHtml("""
        <h2>DISCLAIMER AND TERMS OF USE</h2>
        <p>This EdgeView Migration Tool is provided "AS IS" without warranty of any kind.
        Zella Technologies is not responsible for any damages, data loss, or service
        interruptions that may arise from the use of this tool.</p>
        
        <h3>IMPORTANT:</h3>
        <ul>
            <li>Not affiliated with Ribbon Communications or EdgeView platforms</li>
            <li>Designed specifically for EdgeMarc devices only</li>
            <li>Users are responsible for backing up configurations</li>
            <li>Migration may cause temporary service interruptions</li>
            <li>Some configuration changes may not be automatically reverted</li>
        </ul>
        
        <p><b>By clicking "Accept", you acknowledge that you have read and agree to these terms.</b></p>
        """)
        layout.addWidget(disclaimer)
        
        # Buttons
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        
        accept_btn = QPushButton("Accept")
        accept_btn.clicked.connect(self.accept)
        accept_btn.setDefault(True)
        button_layout.addWidget(accept_btn)
        
        layout.addLayout(button_layout)
        self.setLayout(layout)


class EdgeViewMigrationTool(QMainWindow):
    """Main application window"""
    
    def __init__(self):
        super().__init__()
        self.devices = []
        self.selected_devices = []
        self.migration_results = []
        self.migration_worker = None
        self.public_ip = "Detecting..."
        self.source_collections = []  # Track source collections for dropdown
        self.target_collections = []  # Track target collections for dropdown
        self.settings = QSettings("ZellaTech", "EdgeViewMigration")
        
        self.init_ui()
        self.load_settings()
        self.get_public_ip()
        
    def init_ui(self):
        """Initialize the user interface"""
        self.setWindowTitle("EdgeView Migration Tool v1.0.0")
        self.setMinimumSize(1000, 700)
        
        # Central widget
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # Main layout
        main_layout = QVBoxLayout()
        central_widget.setLayout(main_layout)
        
        # Header
        header = QLabel("EdgeView Migration Tool")
        header.setAlignment(Qt.AlignCenter)
        header_font = QFont()
        header_font.setPointSize(20)
        header_font.setBold(True)
        header.setFont(header_font)
        header.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
                             "stop:0 #667eea, stop:1 #764ba2); "
                             "color: white; padding: 20px; border-radius: 5px;")
        main_layout.addWidget(header)
        
        # Subtitle
        subtitle = QLabel("for EdgeMarc Devices | by Zella Technologies")
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setStyleSheet("color: #666; padding: 5px;")
        main_layout.addWidget(subtitle)
        
        # Tab widget
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)
        
        # Create tabs
        self.create_settings_tab()
        self.create_collections_tab()
        self.create_devices_tab()
        self.create_migration_tab()
        
        # Status bar
        self.status_label = QLabel("Ready")
        self.statusBar().addWidget(self.status_label)
        
        # Connection status label
        self.connection_label = QLabel("Ready")
        self.statusBar().addPermanentWidget(self.connection_label)
    
    def create_settings_tab(self):
        """Create settings tab"""
        tab = QWidget()
        layout = QVBoxLayout()
        
        # Source API settings
        source_group = QGroupBox("Source EdgeView API")
        source_layout = QGridLayout()
        
        source_layout.addWidget(QLabel("API Hostname:"), 0, 0)
        self.source_host = QLineEdit()
        self.source_host.setPlaceholderText("example.com")
        source_layout.addWidget(self.source_host, 0, 1)
        
        source_layout.addWidget(QLabel("API Key:"), 1, 0)
        self.source_key = QLineEdit()
        self.source_key.setEchoMode(QLineEdit.Password)
        self.source_key.setPlaceholderText("Enter API key")
        source_layout.addWidget(self.source_key, 1, 1)
        
        self.test_source_btn = QPushButton("Test Connection")
        self.test_source_btn.clicked.connect(lambda: self.test_connection("source"))
        source_layout.addWidget(self.test_source_btn, 2, 0)
        
        self.source_status = QLabel("")
        source_layout.addWidget(self.source_status, 2, 1)
        
        source_group.setLayout(source_layout)
        layout.addWidget(source_group)
        
        # Target API settings
        target_group = QGroupBox("Target EdgeView API")
        target_layout = QGridLayout()
        
        target_layout.addWidget(QLabel("API Hostname:"), 0, 0)
        self.target_host = QLineEdit()
        self.target_host.setText("c2ehe1.cloud2edge.rbbn.com")
        target_layout.addWidget(self.target_host, 0, 1)
        
        target_layout.addWidget(QLabel("API Key:"), 1, 0)
        self.target_key = QLineEdit()
        self.target_key.setEchoMode(QLineEdit.Password)
        self.target_key.setPlaceholderText("Enter API key")
        target_layout.addWidget(self.target_key, 1, 1)
        
        self.test_target_btn = QPushButton("Test Connection")
        self.test_target_btn.clicked.connect(lambda: self.test_connection("target"))
        target_layout.addWidget(self.test_target_btn, 2, 0)
        
        self.target_status = QLabel("")
        target_layout.addWidget(self.target_status, 2, 1)
        
        target_group.setLayout(target_layout)
        layout.addWidget(target_group)
        
        # SSH settings
        ssh_group = QGroupBox("SSH Configuration")
        ssh_layout = QGridLayout()
        
        # SSH credential options  
        ssh_layout.addWidget(QLabel("SSH Credentials:"), 0, 0)
        
        self.ssh_option_group = QGroupBox()
        ssh_option_layout = QVBoxLayout()
        
        # Use radio buttons for mutually exclusive options
        self.ssh_button_group = QButtonGroup()
        
        self.ssh_ask_each = QRadioButton("Ask for credentials for each connection")
        self.ssh_ask_each.setChecked(True)
        self.ssh_ask_each.toggled.connect(self.toggle_ssh_inputs)
        self.ssh_button_group.addButton(self.ssh_ask_each)
        ssh_option_layout.addWidget(self.ssh_ask_each)
        
        self.ssh_use_same = QRadioButton("Use same credentials for all connections")
        self.ssh_use_same.toggled.connect(self.toggle_ssh_inputs)
        self.ssh_button_group.addButton(self.ssh_use_same)
        ssh_option_layout.addWidget(self.ssh_use_same)
        
        self.ssh_option_group.setLayout(ssh_option_layout)
        ssh_layout.addWidget(self.ssh_option_group, 0, 1)
        
        ssh_layout.addWidget(QLabel("SSH Username:"), 1, 0)
        self.ssh_username = QLineEdit()
        self.ssh_username.setPlaceholderText("Enter username (no default)")
        self.ssh_username.setEnabled(False)
        ssh_layout.addWidget(self.ssh_username, 1, 1)
        
        ssh_layout.addWidget(QLabel("SSH Password:"), 2, 0)
        self.ssh_password = QLineEdit()
        self.ssh_password.setEchoMode(QLineEdit.Password)
        self.ssh_password.setPlaceholderText("Enter SSH password")
        self.ssh_password.setEnabled(False)
        ssh_layout.addWidget(self.ssh_password, 2, 1)
        
        ssh_group.setLayout(ssh_layout)
        layout.addWidget(ssh_group)
        
        # Save/Load settings buttons
        button_layout = QHBoxLayout()
        
        save_btn = QPushButton("Save Settings")
        save_btn.clicked.connect(self.save_settings)
        button_layout.addWidget(save_btn)
        
        load_env_btn = QPushButton("Load from .env")
        load_env_btn.clicked.connect(self.load_env_file)
        button_layout.addWidget(load_env_btn)
        
        button_layout.addStretch()
        layout.addLayout(button_layout)
        
        layout.addStretch()
        tab.setLayout(layout)
        self.tabs.addTab(tab, "Settings")
    
    def create_collections_tab(self):
        """Create collections management tab"""
        tab = QWidget()
        layout = QVBoxLayout()
        
        # Buttons
        button_layout = QHBoxLayout()
        
        fetch_btn = QPushButton("Fetch Collections")
        fetch_btn.clicked.connect(self.fetch_collections)
        button_layout.addWidget(fetch_btn)
        
        self.create_collection_btn = QPushButton("Create Target Collection")
        self.create_collection_btn.clicked.connect(self.create_collection)
        self.create_collection_btn.setEnabled(False)  # Disabled until collections fetched
        button_layout.addWidget(self.create_collection_btn)
        
        self.copy_hierarchy_btn = QPushButton("Copy Target Hierarchy from Source")
        self.copy_hierarchy_btn.clicked.connect(self.copy_hierarchy)
        self.copy_hierarchy_btn.setEnabled(False)  # Disabled until collections fetched
        button_layout.addWidget(self.copy_hierarchy_btn)
        
        button_layout.addStretch()
        layout.addLayout(button_layout)
        
        # Split view for source and target collections
        splitter = QSplitter(Qt.Horizontal)
        
        # Source collections
        source_group = QGroupBox("Source Collections")
        source_layout = QVBoxLayout()
        self.source_collections_tree = QTreeWidget()
        self.source_collections_tree.setHeaderLabel("Collections")
        source_layout.addWidget(self.source_collections_tree)
        source_group.setLayout(source_layout)
        splitter.addWidget(source_group)
        
        # Target collections
        target_group = QGroupBox("Target Collections")
        target_layout = QVBoxLayout()
        self.target_collections_tree = QTreeWidget()
        self.target_collections_tree.setHeaderLabel("Collections")
        target_layout.addWidget(self.target_collections_tree)
        target_group.setLayout(target_layout)
        splitter.addWidget(target_group)
        
        layout.addWidget(splitter)
        
        tab.setLayout(layout)
        self.tabs.addTab(tab, "Collection Management")
    
    def create_devices_tab(self):
        """Create devices tab"""
        tab = QWidget()
        layout = QVBoxLayout()
        
        # Public IP display
        ip_group = QGroupBox("My IP")
        ip_layout = QVBoxLayout()
        
        self.public_ip_label = QLabel("Your public IP: Detecting...")
        ip_layout.addWidget(self.public_ip_label)
        
        ip_note = QLabel("This tool will need to connect via SSH to your EdgeMarc device(s) that you want to migrate.\n"
                        "It will confirm that your IP is in the trusted list for the device(s) if you have trusted hosts enabled\n"
                        "and ensure SSH is enabled on the device(s).")
        ip_note.setWordWrap(True)
        ip_note.setStyleSheet("color: #666; font-size: 12px;")
        ip_layout.addWidget(ip_note)
        
        ip_group.setLayout(ip_layout)
        layout.addWidget(ip_group)
        
        # Required agreements
        agreements_group = QGroupBox("Required Agreements")
        agreements_layout = QVBoxLayout()
        
        self.agreement1 = QCheckBox("I understand and accept the changes that will be made.")
        self.agreement1.stateChanged.connect(self.check_agreements)
        agreements_layout.addWidget(self.agreement1)
        
        self.agreement2 = QCheckBox("This tool may not revert any SSH and/or trusted hosts settings back to the original configuration. "
                                   "You are responsible to check the security and configurations on the device(s) after using this tool.")
        self.agreement2.stateChanged.connect(self.check_agreements)
        agreements_layout.addWidget(self.agreement2)
        
        self.agreement3 = QCheckBox("I have already added all of my Devices in the Auto-Provision section in Target EdgeView "
                                   "and removed all of my devices from the Auto-Provision section in the Source EdgeView.")
        self.agreement3.stateChanged.connect(self.check_agreements)
        agreements_layout.addWidget(self.agreement3)
        
        self.agreement4 = QCheckBox("I understand the device(s) may lose internet for a few minutes during the migration, may go offline etc.")
        self.agreement4.stateChanged.connect(self.check_agreements)
        agreements_layout.addWidget(self.agreement4)
        
        self.agreement5 = QCheckBox("I understand my source device will be Deleted (not purged) and if I want to have the devices data "
                                   "such as call logs removed from the source, I will need to contact the source platform provider after the migration.")
        self.agreement5.stateChanged.connect(self.check_agreements)
        agreements_layout.addWidget(self.agreement5)
        
        agreements_group.setLayout(agreements_layout)
        layout.addWidget(agreements_group)
        
        # Device controls
        control_layout = QHBoxLayout()
        
        self.fetch_devices_btn = QPushButton("Fetch Devices")
        self.fetch_devices_btn.clicked.connect(self.fetch_devices)
        self.fetch_devices_btn.setEnabled(False)  # Disabled until agreements checked
        control_layout.addWidget(self.fetch_devices_btn)
        
        self.select_all_btn = QPushButton("Select All")
        self.select_all_btn.clicked.connect(self.select_all_devices)
        self.select_all_btn.setEnabled(False)  # Disabled until agreements checked
        control_layout.addWidget(self.select_all_btn)
        
        self.select_none_btn = QPushButton("Select None")
        self.select_none_btn.clicked.connect(self.select_no_devices)
        self.select_none_btn.setEnabled(False)  # Disabled until agreements checked
        control_layout.addWidget(self.select_none_btn)
        
        self.device_count_label = QLabel("0 devices selected")
        control_layout.addWidget(self.device_count_label)
        
        control_layout.addStretch()
        
        # Start Migration button (disabled until devices selected)
        self.start_migration_btn = QPushButton("Start Migration")
        self.start_migration_btn.clicked.connect(lambda: self.start_migration(dry_run=False))
        self.start_migration_btn.setEnabled(False)
        self.start_migration_btn.setStyleSheet("QPushButton { background-color: #4CAF50; color: white; "
                                               "padding: 10px; font-weight: bold; }")
        control_layout.addWidget(self.start_migration_btn)
        
        layout.addLayout(control_layout)
        
        # Device table
        self.device_table = QTableWidget()
        self.device_table.setColumnCount(6)
        self.device_table.setHorizontalHeaderLabels([
            "Select", "MAC Address", "Model", "Firmware", "Collection", "Last Contact"
        ])
        
        # Show row numbers
        self.device_table.verticalHeader().setVisible(True)
        
        # Configure column sizing - set minimum widths and stretch behavior
        header = self.device_table.horizontalHeader()
        
        # Set section resize modes
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)  # Select - small checkbox
        header.setSectionResizeMode(1, QHeaderView.Interactive)  # MAC Address - user resizable
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)  # Model
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)  # Firmware  
        header.setSectionResizeMode(4, QHeaderView.Stretch)  # Collection - takes remaining space
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)  # Last Contact
        
        # Set minimum column widths
        self.device_table.setColumnWidth(1, 150)  # MAC Address minimum width
        
        layout.addWidget(self.device_table)
        
        tab.setLayout(layout)
        self.tabs.addTab(tab, "Devices")
    
    def create_migration_tab(self):
        """Create migration tab"""
        tab = QWidget()
        layout = QVBoxLayout()
        
        # Migration controls
        control_layout = QHBoxLayout()
        
        self.stop_migration_btn = QPushButton("Stop Migration")
        self.stop_migration_btn.clicked.connect(self.stop_migration)
        self.stop_migration_btn.setEnabled(False)
        self.stop_migration_btn.setStyleSheet("QPushButton { background-color: #f44336; color: white; "
                                              "padding: 10px; font-weight: bold; }")
        control_layout.addWidget(self.stop_migration_btn)
        
        export_btn = QPushButton("Export Results")
        export_btn.clicked.connect(self.export_results)
        control_layout.addWidget(export_btn)
        
        control_layout.addStretch()
        layout.addLayout(control_layout)
        
        # Progress bar
        self.migration_progress = QProgressBar()
        layout.addWidget(self.migration_progress)
        
        # Statistics
        stats_group = QGroupBox("Migration Statistics")
        stats_layout = QHBoxLayout()
        
        self.stats_labels = {}
        for stat in ["Running", "Remaining", "Success", "Warning", "Failed"]:
            stat_widget = QWidget()
            stat_layout_v = QVBoxLayout()
            
            value_label = QLabel("0")
            value_label.setAlignment(Qt.AlignCenter)
            value_font = QFont()
            value_font.setPointSize(24)
            value_font.setBold(True)
            value_label.setFont(value_font)
            
            name_label = QLabel(stat)
            name_label.setAlignment(Qt.AlignCenter)
            
            stat_layout_v.addWidget(value_label)
            stat_layout_v.addWidget(name_label)
            stat_widget.setLayout(stat_layout_v)
            
            self.stats_labels[stat.lower()] = value_label
            stats_layout.addWidget(stat_widget)
        
        stats_group.setLayout(stats_layout)
        layout.addWidget(stats_group)
        
        # Migration log
        log_group = QGroupBox("Migration Log")
        log_layout = QVBoxLayout()
        
        self.migration_log = QTextEdit()
        self.migration_log.setReadOnly(True)
        log_layout.addWidget(self.migration_log)
        
        log_group.setLayout(log_layout)
        layout.addWidget(log_group)
        
        tab.setLayout(layout)
        self.tabs.addTab(tab, "Migration")
    
    def test_connection(self, connection_type):
        """Test API connection"""
        if connection_type == "source":
            host = self.source_host.text()
            api_key = self.source_key.text()
            status_label = self.source_status
        else:
            host = self.target_host.text()
            api_key = self.target_key.text()
            status_label = self.target_status
        
        if not host or not api_key:
            QMessageBox.warning(self, "Warning", f"Please enter {connection_type} API credentials")
            return
        
        status_label.setText("Testing...")
        status_label.setStyleSheet("color: orange;")
        
        # Run test in thread
        self.api_worker = APIWorker(f"test_{connection_type}", {'host': host, 'api_key': api_key})
        self.api_worker.finished.connect(lambda success, msg: self.on_test_complete(success, msg, status_label))
        self.api_worker.start()
    
    def on_test_complete(self, success, message, status_label):
        """Handle test completion"""
        if success:
            status_label.setText("✓ Connected")
            status_label.setStyleSheet("color: green;")
        else:
            status_label.setText("✗ Failed")
            status_label.setStyleSheet("color: red;")
        
        self.status_label.setText(message)
    
    def fetch_devices(self):
        """Fetch devices from source"""
        host = self.source_host.text()
        api_key = self.source_key.text()
        
        if not host or not api_key:
            QMessageBox.warning(self, "Warning", "Please configure source API settings first")
            return
        
        self.status_label.setText("Fetching devices...")
        
        # Run fetch in thread
        self.api_worker = APIWorker("fetch_devices", {'host': host, 'api_key': api_key})
        self.api_worker.devices_fetched.connect(self.on_devices_fetched)
        self.api_worker.finished.connect(lambda success, msg: self.status_label.setText(msg))
        self.api_worker.start()
    
    def on_devices_fetched(self, devices):
        """Handle fetched devices"""
        self.devices = devices
        self.device_table.setRowCount(len(devices))
        
        for row, device in enumerate(devices):
            # Set row header to show row number starting from 1
            self.device_table.setVerticalHeaderItem(row, QTableWidgetItem(str(row + 1)))
            
            # Checkbox
            checkbox = QCheckBox()
            checkbox.stateChanged.connect(self.update_device_count)
            self.device_table.setCellWidget(row, 0, checkbox)
            
            # Device details
            self.device_table.setItem(row, 1, QTableWidgetItem(device['mac']))
            self.device_table.setItem(row, 2, QTableWidgetItem(device['model']))
            self.device_table.setItem(row, 3, QTableWidgetItem(device['firmware']))
            self.device_table.setItem(row, 4, QTableWidgetItem(device['collection']))
            self.device_table.setItem(row, 5, QTableWidgetItem(device['last_contact']))
        
        # Enable select buttons if devices were fetched and agreements are checked
        if devices and self.agreement1.isChecked() and self.agreement2.isChecked() and \
           self.agreement3.isChecked() and self.agreement4.isChecked() and self.agreement5.isChecked():
            self.select_all_btn.setEnabled(True)
            self.select_none_btn.setEnabled(True)
        
        # Resize columns to contents after loading data
        self.device_table.resizeColumnsToContents()
        
        # But ensure MAC Address has minimum width and Collection stretches
        self.device_table.setColumnWidth(1, max(150, self.device_table.columnWidth(1)))  # MAC min 150px
        
        self.update_device_count()
    
    def select_all_devices(self):
        """Select all devices"""
        for row in range(self.device_table.rowCount()):
            checkbox = self.device_table.cellWidget(row, 0)
            if checkbox:
                checkbox.setChecked(True)
        self.update_device_count()
    
    def select_no_devices(self):
        """Deselect all devices"""
        for row in range(self.device_table.rowCount()):
            checkbox = self.device_table.cellWidget(row, 0)
            if checkbox:
                checkbox.setChecked(False)
        self.update_device_count()
    
    def update_device_count(self):
        """Update selected device count"""
        count = 0
        for row in range(self.device_table.rowCount()):
            checkbox = self.device_table.cellWidget(row, 0)
            if checkbox and checkbox.isChecked():
                count += 1
        
        self.device_count_label.setText(f"{count} devices selected")
        
        # Enable Start Migration and Test Run buttons only if devices are selected and agreements checked
        can_migrate = (count > 0 and 
                      self.agreement1.isChecked() and 
                      self.agreement2.isChecked() and 
                      self.agreement3.isChecked() and 
                      self.agreement4.isChecked() and 
                      self.agreement5.isChecked())
        
        if hasattr(self, 'start_migration_btn'):
            self.start_migration_btn.setEnabled(can_migrate)
    
    def start_migration(self, dry_run=False):
        """Start migration process"""
        # Check all 5 agreements
        if not (self.agreement1.isChecked() and self.agreement2.isChecked() and 
                self.agreement3.isChecked() and self.agreement4.isChecked() and 
                self.agreement5.isChecked()):
            QMessageBox.warning(self, "Warning", "Please accept all required agreements")
            return
        
        # Check SSH credentials if using same for all
        if self.ssh_use_same.isChecked():
            if not self.ssh_username.text() or not self.ssh_password.text():
                QMessageBox.warning(self, "Warning", 
                    "Please enter SSH username and password, or select 'Ask for each device'")
                return
        
        # Get selected devices
        self.selected_devices = []
        for row in range(self.device_table.rowCount()):
            checkbox = self.device_table.cellWidget(row, 0)
            if checkbox and checkbox.isChecked():
                self.selected_devices.append(self.devices[row])
        
        if not self.selected_devices:
            QMessageBox.warning(self, "Warning", "Please select at least one device")
            return
        
        # Show different confirmations for dry run vs real migration
        device_list = "\n".join([f"  • {d['mac']} - {d['model']} ({d['collection']})" 
                                 for d in self.selected_devices[:10]])
        if len(self.selected_devices) > 10:
            device_list += f"\n  ... and {len(self.selected_devices) - 10} more devices"
        
        if dry_run:
            # Test run confirmation
            msg = f"TEST RUN - DRY RUN MODE\n\n"
            msg += f"This will simulate migration for {len(self.selected_devices)} device(s):\n\n"
            msg += device_list
            msg += "\n\nNO CHANGES will be made to:\n"
            msg += "• Device configurations\n"
            msg += "• Source EdgeView\n"
            msg += "• Target EdgeView\n\n"
            msg += "This will only verify connectivity and show what would happen.\n\n"
            msg += "Proceed with test run?"
            
            reply = QMessageBox.information(
                self, "Test Run Confirmation",
                msg,
                QMessageBox.Yes | QMessageBox.No
            )
        else:
            # Real migration confirmation
            warning_msg = f"⚠️ CRITICAL MIGRATION WARNING ⚠️\n\n"
            warning_msg += f"You are about to migrate {len(self.selected_devices)} device(s):\n\n"
            warning_msg += device_list
            warning_msg += "\n\nThis will:\n"
            warning_msg += "• DELETE devices from the source EdgeView\n"
            warning_msg += "• Modify device configurations via SSH\n"
            warning_msg += "• Point devices to the target EdgeView\n"
            warning_msg += "• Devices may lose connectivity temporarily\n\n"
            warning_msg += "This action CANNOT be undone automatically!\n\n"
            warning_msg += "Are you ABSOLUTELY SURE you want to proceed?"
            
            reply = QMessageBox.critical(
                self, "⚠️ Confirm Migration - PRODUCTION CHANGES",
                warning_msg,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No  # Default to No
            )
        
        if reply != QMessageBox.Yes:
            self.status_label.setText("Migration cancelled")
            return
        
        # Prepare UI
        self.start_migration_btn.setEnabled(False)
        self.stop_migration_btn.setEnabled(True)
        self.migration_progress.setValue(0)
        self.migration_progress.setMaximum(len(self.selected_devices))
        self.migration_log.clear()
        self.migration_results = []
        
        # Start migration worker
        config = {
            'source_host': self.source_host.text(),
            'source_api_key': self.source_key.text(),
            'target_host': self.target_host.text(),
            'target_api_key': self.target_key.text(),
            'ssh_ask_each': self.ssh_ask_each.isChecked(),
            'ssh_username': self.ssh_username.text() if self.ssh_use_same.isChecked() else None,
            'ssh_password': self.ssh_password.text() if self.ssh_use_same.isChecked() else None,
            'dry_run': dry_run  # Pass dry run flag
        }
        
        self.migration_worker = MigrationWorker(self.selected_devices, config)
        self.migration_worker.progress.connect(self.update_migration_progress)
        self.migration_worker.device_status.connect(self.update_device_status)
        self.migration_worker.stats_update.connect(self.update_migration_stats)
        self.migration_worker.request_credentials.connect(self.prompt_for_credentials)
        self.migration_worker.finished.connect(self.on_migration_finished)
        self.migration_worker.start()
        
        self.status_label.setText("Migration in progress...")
    
    def update_migration_progress(self, current, total):
        """Update migration progress bar"""
        self.migration_progress.setValue(current)
    
    def update_device_status(self, mac, status, message):
        """Update device migration status"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # Color code the status
        if status == "success":
            color = "green"
            symbol = "✓"
        elif status == "warning":
            color = "orange"
            symbol = "⚠"
        else:
            color = "red"
            symbol = "✗"
        
        log_entry = f'<span style="color: {color};">[{timestamp}] {symbol} {mac}: {message}</span>'
        self.migration_log.append(log_entry)
        
        # Store result
        self.migration_results.append({
            'mac': mac,
            'status': status,
            'message': message,
            'timestamp': timestamp
        })
    
    def update_migration_stats(self, stats):
        """Update migration statistics"""
        for key, value in stats.items():
            if key in self.stats_labels:
                self.stats_labels[key].setText(str(value))
    
    def prompt_for_credentials(self, device_mac):
        """Prompt user for SSH credentials for a specific device"""
        dialog = SSHCredentialsDialog(device_mac, self)
        if dialog.exec_() == QDialog.Accepted:
            username, password = dialog.get_credentials()
            if username and password:
                self.migration_worker.set_credentials(username, password)
            else:
                # User didn't provide credentials
                self.migration_worker.set_credentials("", "")
        else:
            # User cancelled
            self.migration_worker.set_credentials("", "")
    
    def stop_migration(self):
        """Stop migration process"""
        if self.migration_worker:
            self.migration_worker.stop()
            self.status_label.setText("Stopping migration...")
    
    def on_migration_finished(self):
        """Handle migration completion"""
        self.start_migration_btn.setEnabled(True)
        self.stop_migration_btn.setEnabled(False)
        self.status_label.setText("Migration completed")
        
        # Show summary
        success = sum(1 for r in self.migration_results if r['status'] == 'success')
        warning = sum(1 for r in self.migration_results if r['status'] == 'warning')
        failed = sum(1 for r in self.migration_results if r['status'] == 'failed')
        
        QMessageBox.information(
            self, "Migration Complete",
            f"Migration completed!\n\n"
            f"Success: {success}\n"
            f"Warnings: {warning}\n"
            f"Failed: {failed}"
        )
    
    def export_results(self):
        """Export migration results to CSV"""
        if not self.migration_results:
            QMessageBox.warning(self, "Warning", "No migration results to export")
            return
        
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export Results",
            f"migration_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            "CSV Files (*.csv)"
        )
        
        if filename:
            try:
                with open(filename, 'w', newline='') as csvfile:
                    fieldnames = ['Device MAC', 'Status', 'Message', 'Timestamp']
                    writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                    
                    writer.writeheader()
                    for result in self.migration_results:
                        writer.writerow({
                            'Device MAC': result['mac'],
                            'Status': result['status'],
                            'Message': result['message'],
                            'Timestamp': result['timestamp']
                        })
                
                QMessageBox.information(self, "Success", f"Results exported to {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to export results: {str(e)}")
    
    def fetch_collections(self):
        """Fetch collections from both platforms"""
        source_host = self.source_host.text()
        source_key = self.source_key.text()
        target_host = self.target_host.text()
        target_key = self.target_key.text()
        
        if not source_host or not source_key:
            QMessageBox.warning(self, "Warning", "Please configure source API settings first")
            return
            
        if not target_host or not target_key:
            QMessageBox.warning(self, "Warning", "Please configure target API settings first")
            return
        
        self.status_label.setText("Fetching collections from source...")
        
        # Fetch source collections
        self.source_api_worker = APIWorker("fetch_collections", {'host': source_host, 'api_key': source_key})
        self.source_api_worker.collections_fetched.connect(lambda cols: self.on_source_collections_fetched(cols))
        self.source_api_worker.finished.connect(lambda success, msg: self.on_source_fetch_complete(success, msg))
        self.source_api_worker.start()
        
        # Fetch target collections
        self.target_api_worker = APIWorker("fetch_collections", {'host': target_host, 'api_key': target_key})
        self.target_api_worker.collections_fetched.connect(lambda cols: self.on_target_collections_fetched(cols))
        self.target_api_worker.finished.connect(lambda success, msg: self.on_target_fetch_complete(success, msg))
        self.target_api_worker.start()
    
    def on_source_collections_fetched(self, collections):
        """Handle fetched source collections"""
        # Store collections for the copy dialog
        self.source_collections = []
        for collection in collections:
            if isinstance(collection, str):
                self.source_collections.append(collection)
            elif isinstance(collection, dict):
                # Extract the full path from the collection object
                path = (collection.get('path') or 
                       collection.get('collectionPath') or 
                       collection.get('collection') or 
                       collection.get('name') or '')
                if 'name' in collection and 'path' in collection and collection['path']:
                    path = f"{collection['path']}:{collection['name']}"
                if path:
                    self.source_collections.append(path)
        
        self.source_collections_tree.clear()
        self.populate_collection_tree(self.source_collections_tree, collections)
        
        # Enable copy button if both source and target collections are loaded
        if hasattr(self, 'copy_hierarchy_btn') and hasattr(self, 'target_collections') and self.target_collections:
            self.copy_hierarchy_btn.setEnabled(True)
    
    def on_target_collections_fetched(self, collections):
        """Handle fetched target collections"""
        # Store collections for the create dialog
        self.target_collections = []
        for collection in collections:
            if isinstance(collection, str):
                self.target_collections.append(collection)
            elif isinstance(collection, dict):
                # Extract the full path from the collection object
                path = (collection.get('path') or 
                       collection.get('collectionPath') or 
                       collection.get('collection') or 
                       collection.get('name') or '')
                if 'name' in collection and 'path' in collection and collection['path']:
                    path = f"{collection['path']}:{collection['name']}"
                if path:
                    self.target_collections.append(path)
        
        self.target_collections_tree.clear()
        self.populate_collection_tree(self.target_collections_tree, collections)
        
        # Enable collection management buttons now that target collections are loaded
        if hasattr(self, 'create_collection_btn'):
            self.create_collection_btn.setEnabled(True)
        if hasattr(self, 'copy_hierarchy_btn') and hasattr(self, 'source_collections') and self.source_collections:
            self.copy_hierarchy_btn.setEnabled(True)
    
    def populate_collection_tree(self, tree_widget, collections):
        """Populate a tree widget with collections"""
        # Clear existing items
        tree_widget.clear()
        
        if not collections:
            # No collections, show a message
            item = QTreeWidgetItem(tree_widget)
            item.setText(0, "(No collections found)")
            return
        
        # Build hierarchy from collection paths
        # Use a dictionary to track all items by their full path
        tree_items = {}
        all_paths = set()
        
        # First pass: collect all paths
        for collection in collections:
            full_path = None
            
            # Handle different collection formats
            if isinstance(collection, str):
                # Collection is just a path string like "parent:child:grandchild"
                full_path = collection
            elif isinstance(collection, dict):
                # Collection is an object
                # Try different possible field names for the full path
                full_path = (collection.get('path') or 
                           collection.get('collectionPath') or 
                           collection.get('collection') or 
                           collection.get('name') or 
                           collection.get('id') or '')
                
                # If we have a name and path separately, combine them
                if 'name' in collection and 'path' in collection and collection['path']:
                    name = collection['name']
                    path = collection['path']
                    # Combine path and name to get full path
                    full_path = f"{path}:{name}"
                elif 'name' in collection:
                    full_path = collection['name']
            
            if full_path:
                all_paths.add(full_path)
                # Also add all parent paths
                parts = full_path.split(':')
                for i in range(1, len(parts)):
                    parent_path = ':'.join(parts[:i])
                    all_paths.add(parent_path)
        
        # Sort paths first by depth (number of colons), then alphabetically within each level
        sorted_paths = sorted(all_paths, key=lambda x: (x.count(':'), x.lower()))
        
        # Second pass: create tree items for all paths
        for full_path in sorted_paths:
            if not full_path or full_path in tree_items:
                continue
                
            path_parts = full_path.split(':')
            
            if len(path_parts) == 1:
                # Root level item
                item = QTreeWidgetItem(tree_widget)
                item.setText(0, path_parts[0])
                tree_items[full_path] = item
            else:
                # Nested item - find or create parent
                parent_path = ':'.join(path_parts[:-1])
                parent_item = tree_items.get(parent_path)
                
                if not parent_item:
                    # Parent doesn't exist, create it recursively
                    # This shouldn't happen if we sorted correctly, but just in case
                    parent_parts = parent_path.split(':')
                    current_parent = tree_widget
                    current_path = ""
                    
                    for part in parent_parts:
                        if current_path:
                            current_path += ":"
                        current_path += part
                        
                        if current_path not in tree_items:
                            new_item = QTreeWidgetItem(current_parent if isinstance(current_parent, QTreeWidget) else current_parent)
                            new_item.setText(0, part)
                            tree_items[current_path] = new_item
                            current_parent = new_item
                        else:
                            current_parent = tree_items[current_path]
                    
                    parent_item = current_parent
                
                # Now create the child item
                item = QTreeWidgetItem(parent_item)
                item.setText(0, path_parts[-1])
                tree_items[full_path] = item
        
        # Sort items alphabetically and expand all to show the full hierarchy
        if tree_widget.topLevelItemCount() > 0:
            tree_widget.sortItems(0, Qt.AscendingOrder)
            tree_widget.expandAll()
        else:
            # Still no items after processing, show message
            item = QTreeWidgetItem(tree_widget)
            item.setText(0, "(No collections to display)")
    
    def on_source_fetch_complete(self, success, message):
        """Handle source fetch completion"""
        if not success:
            self.status_label.setText(f"Source fetch failed: {message}")
        else:
            self.status_label.setText("Collections fetched successfully")
    
    def on_target_fetch_complete(self, success, message):
        """Handle target fetch completion"""
        if not success:
            self.status_label.setText(f"Target fetch failed: {message}")
        else:
            if "Collections fetched" not in self.status_label.text():
                self.status_label.setText("Collections fetched successfully")
    
    def create_collection(self):
        """Create new collection"""
        target_host = self.target_host.text()
        target_key = self.target_key.text()
        
        if not target_host or not target_key:
            QMessageBox.warning(self, "Warning", "Please configure target API settings first")
            return
        
        # Show the create collection dialog
        dialog = CreateCollectionDialog(self.target_collections, self)
        if dialog.exec_() == QDialog.Accepted:
            parent_path, collection_name = dialog.get_collection_details()
            
            if not collection_name:
                QMessageBox.warning(self, "Warning", "Please enter a collection name")
                return
            
            # Make the API call to create the collection
            self.status_label.setText(f"Creating collection '{collection_name}'...")
            
            try:
                # Use the path-based URL format per API specification
                # POST /collection/{encoded_parent_path}/{collection_name}
                if parent_path:
                    encoded_parent = quote(parent_path, safe='')
                    url = f"https://{target_host}/evapi/v1/collection/{encoded_parent}/{quote(collection_name, safe='')}"
                else:
                    # For root level, just use the collection name
                    url = f"https://{target_host}/evapi/v1/collection/{quote(collection_name, safe='')}"
                
                headers = {
                    "accept": "application/json",
                    "Authorization": f"Bearer {target_key}",
                    "Content-Type": "application/json"
                }
                
                # Body format per API specification
                body = {
                    "name": collection_name,
                    "path": parent_path if parent_path else ""
                }
                
                
                response = requests.post(url, headers=headers, json=body, timeout=10)
                
                if response.status_code == 200:  # API spec says 200 for success
                    self.status_label.setText(f"Collection '{collection_name}' created successfully")
                    QMessageBox.information(self, "Success", f"Collection '{collection_name}' has been created")
                    
                    # Refresh collections to show the new one
                    self.fetch_collections()
                elif response.status_code == 409:
                    self.status_label.setText("Collection already exists")
                    QMessageBox.information(self, "Info", f"Collection '{collection_name}' already exists")
                else:
                    # Handle error
                    error_msg = f"Failed to create collection: HTTP {response.status_code}"
                    try:
                        error_data = response.json()
                        if 'message' in error_data:
                            error_msg += f"\n{error_data['message']}"
                        elif 'error' in error_data:
                            error_msg += f"\n{error_data['error']}"
                    except:
                        if response.text:
                            error_msg += f"\n{response.text[:200]}"
                    
                    self.status_label.setText("Collection creation failed")
                    QMessageBox.critical(self, "Error", error_msg)
                    
            except requests.exceptions.RequestException as e:
                self.status_label.setText("Collection creation failed")
                QMessageBox.critical(self, "Error", f"Network error: {str(e)}")
            except Exception as e:
                self.status_label.setText("Collection creation failed")
                QMessageBox.critical(self, "Error", f"Failed to create collection: {str(e)}")
    
    def copy_hierarchy(self):
        """Copy collection hierarchy"""
        if not self.source_collections or not self.target_collections:
            # No collections loaded yet, fetch them first
            reply = QMessageBox.question(
                self, "No Collections Loaded",
                "Collections haven't been loaded yet. Fetch them now?",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self.fetch_collections()
            return
        
        # Show the copy hierarchy dialog
        dialog = CopyHierarchyDialog(self.source_collections, self.target_collections, self)
        if dialog.exec_() == QDialog.Accepted:
            source_path, target_parent = dialog.get_copy_details()
            
            if not source_path:
                QMessageBox.warning(self, "Warning", "Please select a source collection to copy")
                return
            
            # Get all collections that are part of this hierarchy
            collections_to_copy = []
            for collection_path in self.source_collections:
                # Only include CHILDREN of the selected collection, not the collection itself
                if collection_path.startswith(f"{source_path}:"):
                    collections_to_copy.append(collection_path)
            
            
            if not collections_to_copy:
                QMessageBox.information(
                    self, "No Children to Copy",
                    f"The selected source collection '{source_path}' has no child collections to copy."
                )
                return
            
            # Build the new paths for target
            new_collections = []
            
            # For each child collection in the source hierarchy
            for collection_path in collections_to_copy:
                # Get the path relative to the source parent
                relative_path = collection_path[len(source_path)+1:]  # Remove "source_path:" prefix
                
                # Build the new path directly under the target parent
                if target_parent:
                    new_path = f"{target_parent}:{relative_path}"
                else:
                    new_path = relative_path
                
                new_collections.append(new_path)
            
            
            # Remove collections that already exist in target
            collections_to_create = []
            already_exists = []
            for new_path in new_collections:
                if new_path in self.target_collections:
                    already_exists.append(new_path)
                else:
                    collections_to_create.append(new_path)
            
            if not collections_to_create:
                QMessageBox.information(
                    self, "Nothing to Copy",
                    f"All collections already exist in the target.\n\n"
                    f"Collections that already exist:\n" + "\n".join(already_exists[:5])
                )
                return
            
            # Confirm the operation
            message = f"This will copy {len(collections_to_create)} child collection(s) to the target.\n\n"
            message += f"Copying children from: {source_path}\n"
            message += f"To target parent: {target_parent or '(Root Level)'}\n"
            if already_exists:
                message += f"\n{len(already_exists)} collection(s) already exist and will be skipped.\n"
            message += "\nNote: Only child collections are copied, not the selected source collection itself.\n"
            message += "\nContinue?"
            
            reply = QMessageBox.question(
                self, "Confirm Copy",
                message,
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                self.status_label.setText(f"Copying {len(collections_to_create)} collections...")
                
                # Get target API credentials
                target_host = self.target_host.text()
                target_key = self.target_key.text()
                
                if not target_host or not target_key:
                    QMessageBox.warning(self, "Warning", "Please configure target API settings first")
                    return
                
                created_count = 0
                failed_count = 0
                skipped_count = len(already_exists)
                failed_collections = []
                
                # Create a progress dialog
                from PyQt5.QtWidgets import QProgressDialog
                progress = QProgressDialog("Creating collections...", "Cancel", 0, len(collections_to_create), self)
                progress.setWindowTitle("Copying Hierarchy")
                progress.setWindowModality(Qt.WindowModal)
                progress.setMinimumDuration(0)
                progress.setValue(0)
                
                # Create each collection in order (parents before children)
                for idx, new_path in enumerate(sorted(collections_to_create, key=lambda x: x.count(':'))):
                    if progress.wasCanceled():
                        break
                    
                    progress.setLabelText(f"Creating: {new_path}")
                    progress.setValue(idx)
                    
                    # Extract collection name and parent path
                    if ':' in new_path:
                        path_parts = new_path.split(':')
                        collection_name = path_parts[-1]
                        parent_path = ':'.join(path_parts[:-1])
                    else:
                        collection_name = new_path
                        parent_path = ""
                    
                    # Make the API call to create the collection
                    try:
                        # Use the path-based URL format per API specification
                        # POST /collection/{encoded_parent_path}/{collection_name}
                        if parent_path:
                            encoded_parent = quote(parent_path, safe='')
                            url = f"https://{target_host}/evapi/v1/collection/{encoded_parent}/{quote(collection_name, safe='')}"
                        else:
                            # Root level creation might not be allowed
                            url = f"https://{target_host}/evapi/v1/collection/{quote(collection_name, safe='')}"
                        
                        headers = {
                            "accept": "application/json",
                            "Authorization": f"Bearer {target_key}",
                            "Content-Type": "application/json"
                        }
                        
                        # Body per API specification
                        body = {
                            "name": collection_name,
                            "path": parent_path if parent_path else ""
                        }
                        
                        
                        response = requests.post(url, headers=headers, json=body, timeout=10)
                        
                        if response.status_code == 200:  # API spec says 200 for success
                            created_count += 1
                        elif response.status_code == 409:
                            # Collection already exists, that's ok
                            created_count += 1
                        else:
                            failed_count += 1
                            error_msg = f"HTTP {response.status_code}"
                            if response.text:
                                try:
                                    error_data = response.json()
                                    if 'message' in error_data:
                                        error_msg = error_data['message']
                                    elif 'error' in error_data:
                                        error_msg = error_data['error']
                                except:
                                    error_msg += f": {response.text[:100]}"
                            failed_collections.append(f"{new_path}: {error_msg}")
                            
                    except Exception as e:
                        failed_count += 1
                        failed_collections.append(f"{new_path}: {str(e)}")
                
                progress.setValue(len(collections_to_create))
                progress.close()
                
                # Show results
                if failed_count > 0:
                    details = "\n".join(failed_collections[:10])  # Show first 10 failures
                    if len(failed_collections) > 10:
                        details += f"\n... and {len(failed_collections) - 10} more"
                    
                    result_msg = f"Hierarchy copy completed with some errors:\n\n"
                    result_msg += f"Successfully created: {created_count} collections\n"
                    if skipped_count > 0:
                        result_msg += f"Already existed: {skipped_count} collections\n"
                    result_msg += f"Failed: {failed_count} collections\n\n"
                    result_msg += f"Failed collections:\n{details}"
                    
                    QMessageBox.warning(self, "Copy Complete with Errors", result_msg)
                else:
                    result_msg = f"Hierarchy copy completed successfully!\n\n"
                    result_msg += f"Created: {created_count} collections"
                    if skipped_count > 0:
                        result_msg += f"\nSkipped (already existed): {skipped_count} collections"
                    
                    QMessageBox.information(self, "Copy Complete", result_msg)
                
                # Refresh collections to show the new ones
                self.fetch_collections()
    
    def check_agreements(self):
        """Check if all agreements are checked and enable/disable buttons accordingly"""
        all_checked = (
            self.agreement1.isChecked() and
            self.agreement2.isChecked() and
            self.agreement3.isChecked() and
            self.agreement4.isChecked() and
            self.agreement5.isChecked()
        )
        
        # Enable/disable device control buttons
        if hasattr(self, 'fetch_devices_btn'):
            self.fetch_devices_btn.setEnabled(all_checked)
        if hasattr(self, 'select_all_btn'):
            self.select_all_btn.setEnabled(all_checked)
        if hasattr(self, 'select_none_btn'):
            self.select_none_btn.setEnabled(all_checked)
    
    def toggle_ssh_inputs(self):
        """Toggle SSH input fields based on radio button selection"""
        if self.ssh_use_same.isChecked():
            self.ssh_username.setEnabled(True)
            self.ssh_password.setEnabled(True)
        else:  # ssh_ask_each is checked
            self.ssh_username.setEnabled(False)
            self.ssh_password.setEnabled(False)
            self.ssh_username.clear()
            self.ssh_password.clear()
    
    def get_public_ip(self):
        """Get public IP address"""
        try:
            response = requests.get('https://api.ipify.org', timeout=5)
            ip_address = response.text
            self.public_ip_label.setText(f"Your public IP: {ip_address}")
            self.public_ip = ip_address
        except:
            self.public_ip_label.setText("Your public IP: Unable to detect")
            self.public_ip = "Unable to detect"
    
    def save_settings(self):
        """Save settings to QSettings"""
        self.settings.setValue("source_host", self.source_host.text())
        self.settings.setValue("target_host", self.target_host.text())
        # Only save SSH username if explicitly set
        if self.ssh_use_same.isChecked() and self.ssh_username.text():
            self.settings.setValue("ssh_username", self.ssh_username.text())
        
        QMessageBox.information(self, "Success", "Settings saved successfully")
    
    def load_settings(self):
        """Load settings from QSettings"""
        self.source_host.setText(self.settings.value("source_host", ""))
        self.target_host.setText(self.settings.value("target_host", "c2ehe1.cloud2edge.rbbn.com"))
        # Don't load SSH username with a default value
        saved_username = self.settings.value("ssh_username", "")
        if saved_username:
            self.ssh_username.setText(saved_username)
            self.ssh_use_same.setChecked(True)
            self.ssh_ask_each.setChecked(False)
            self.ssh_username.setEnabled(True)
    
    def load_env_file(self):
        """Load settings from .env file"""
        filename, _ = QFileDialog.getOpenFileName(
            self, "Load .env File",
            "", "Environment Files (*.env);;All Files (*)"
        )
        
        if filename:
            try:
                with open(filename, 'r') as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith('#'):
                            key, value = line.split('=', 1)
                            key = key.strip()
                            value = value.strip().strip('"')
                            
                            if key == "SOURCE_API_HOST":
                                self.source_host.setText(value)
                            elif key == "TARGET_API_HOST":
                                self.target_host.setText(value)
                            elif key == "SSH_USERNAME":
                                self.ssh_username.setText(value)
                
                QMessageBox.information(self, "Success", "Settings loaded from .env file")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to load .env file: {str(e)}")
    
    def closeEvent(self, event):
        """Handle window close event"""
        if self.migration_worker and self.migration_worker.isRunning():
            reply = QMessageBox.question(
                self, "Confirm Exit",
                "Migration is in progress. Are you sure you want to exit?",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                if self.migration_worker:
                    self.migration_worker.stop()
                    self.migration_worker.wait()
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()


def main():
    """Main entry point"""
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    
    # Set application icon if available
    icon_path = Path(__file__).parent / "assets" / "icon.png"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    
    # Show disclaimer dialog
    disclaimer = DisclaimerDialog()
    if disclaimer.exec_() != QDialog.Accepted:
        sys.exit(0)
    
    # Show main window
    window = EdgeViewMigrationTool()
    window.show()
    
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()