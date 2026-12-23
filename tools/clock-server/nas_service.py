"""Start the existing voice server with the NAS's read-only provider file."""
import json
import os
from pathlib import Path
import sys

import cloud_voice
import qwen_realtime


def load_providers(path):
    config = json.loads(path.read_text(encoding="utf-8"))
    required = ("DASHSCOPE_API_KEY", "DEEPSEEK_API_KEY", "CLOCKWISE_DEVICE_TOKEN")
    if not isinstance(config, dict) or any(
            not isinstance(config.get(k), str) or not config[k].strip() for k in required):
        raise ValueError("Missing voice credentials in providers.json")
    host = config.get("QWEN_REALTIME_HOST", "")
    qwen_realtime.endpoint(host)
    os.environ.update({k: config[k] for k in required})
    os.environ["QWEN_REALTIME_HOST"] = host


if __name__ == "__main__":
    private = Path("/run/clockwise")
    load_providers(private / "providers.json")
    sys.argv[1:] = ["--bind", os.environ["CLOCKWISE_BIND"], "--port", "8767", "--dashboard",
                    "--cert", str(private / "server.pem"), "--key", str(private / "server-key.pem")]
    cloud_voice.main()
