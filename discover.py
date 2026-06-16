#!/usr/bin/env python3
"""
Run this once to find your Tuya device ID and available data points (DPS).
After running, copy the device ID into your .env file as TUYA_DEVICE_ID.
"""

import os
import json
from dotenv import load_dotenv
import tinytuya

load_dotenv()

ACCESS_ID = os.getenv("TUYA_ACCESS_ID")
ACCESS_SECRET = os.getenv("TUYA_ACCESS_SECRET")

if not ACCESS_ID or not ACCESS_SECRET:
    raise SystemExit("Missing TUYA_ACCESS_ID or TUYA_ACCESS_SECRET in .env")

print("Connecting to Tuya Cloud (EU region)...")
cloud = tinytuya.Cloud(
    apiRegion="eu",
    apiKey=ACCESS_ID,
    apiSecret=ACCESS_SECRET,
)

print("\n=== Devices ===")
devices = cloud.getdevices()
if not devices:
    print("No devices found. Make sure your credentials are correct and devices are linked.")
else:
    for device in devices:
        print(f"\nName:      {device.get('name')}")
        print(f"Device ID: {device.get('id')}")
        print(f"Product:   {device.get('product_name', 'unknown')}")
        print(f"Online:    {device.get('online', False)}")

        device_id = device.get("id")
        print(f"\nFetching status for {device_id}...")
        status = cloud.getstatus(device_id)
        if status and "result" in status:
            print("DPS / data points:")
            for dp in status["result"]:
                print(f"  code={dp.get('code')}  value={dp.get('value')}")
        else:
            print(f"  Could not retrieve status: {status}")

print("\nDone. Copy your device ID above into .env as TUYA_DEVICE_ID=<id>")
