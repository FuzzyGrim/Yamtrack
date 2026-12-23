#!/usr/bin/env python3
"""Smallest MediaLedger plugin: one JSON request on stdin, one JSON answer."""

import json
import sys

request = json.load(sys.stdin)
print(json.dumps({"method": request["method"], "greeting": "hello"}))  # noqa: T201
