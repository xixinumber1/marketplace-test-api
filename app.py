"""
最简单的 AWS Marketplace 注册接口（用于验证测试，部署到 Render）

功能：
- 接收 AWS Marketplace 订阅后跳转过来的 POST 请求
- 把请求里的 x-amzn-marketplace-token 参数原样存到本地文件（tokens_log.jsonl）
- 返回 200

部署平台：Render（免费套餐）
"""

import json
import os
from datetime import datetime, timezone

from flask import Flask, request, jsonify

app = Flask(__name__)

LOG_FILE = os.path.join(os.path.dirname(__file__), "tokens_log.jsonl")


@app.route("/marketplace/register", methods=["POST"])
def marketplace_register():
    # AWS 把 token 放在表单参数里（Content-Type 是 application/x-www-form-urlencoded）
    token = request.form.get("x-amzn-marketplace-token")

    # 兼容一下：有些测试工具可能会用 JSON 或者 query string 发送，做个兜底
    if not token:
        token = request.values.get("x-amzn-marketplace-token")
    if not token and request.is_json:
        token = (request.get_json(silent=True) or {}).get("x-amzn-marketplace-token")

    if not token:
        # 没收到 token，记录一下原始请求方便排查，但依然返回 200（先验证链路通不通）
        record = {
            "received_at": datetime.now(timezone.utc).isoformat(),
            "token": None,
            "warning": "no token found in request",
            "raw_form": dict(request.form),
            "raw_args": dict(request.args),
        }
    else:
        record = {
            "received_at": datetime.now(timezone.utc).isoformat(),
            "token": token,
        }

    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return jsonify({"status": "ok"}), 200


@app.route("/", methods=["GET"])
def health_check():
    # 方便部署后用浏览器直接打开看看是不是活的
    return jsonify({"status": "running"}), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
