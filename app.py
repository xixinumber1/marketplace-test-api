"""
AWS Marketplace 注册接口（用于验证测试，部署到 Render）

功能：
- 接收 AWS Marketplace 订阅后跳转过来的 POST 请求
- 拿到 x-amzn-marketplace-token 后，直接调用 AWS 的 ResolveCustomer API，
  换取 CustomerAWSAccountId / LicenseArn / ProductCode
- 调用 GetEntitlements 查询客户的合同内容
- 把结果存到本地文件（tokens_log.jsonl），返回 200

部署平台：Render（免费套餐）

需要在 Render 的环境变量里配置（Settings -> Environment）：
- AWS_ACCESS_KEY_ID
- AWS_SECRET_ACCESS_KEY
这组 Key 对应的 IAM 用户需要有 aws-marketplace:ResolveCustomer 和
aws-marketplace:GetEntitlements 权限。
"""

import json
import os
from datetime import datetime, timezone

import boto3
from flask import Flask, request, jsonify

app = Flask(__name__)

LOG_FILE = os.path.join(os.path.dirname(__file__), "tokens_log.jsonl")
AWS_REGION = "us-east-1"  # AWS Marketplace 这几个 API 固定要用 us-east-1


def _extract_token(req) -> str | None:
    """从请求里取出 x-amzn-marketplace-token，兼容表单/JSON/query string 几种发送方式。"""
    token = req.form.get("x-amzn-marketplace-token")
    if not token:
        token = req.values.get("x-amzn-marketplace-token")
    if not token and req.is_json:
        token = (req.get_json(silent=True) or {}).get("x-amzn-marketplace-token")
    return token


def _log(record: dict):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


@app.route("/marketplace/register", methods=["POST"])
def marketplace_register():
    token = _extract_token(request)

    if not token:
        _log({
            "received_at": datetime.now(timezone.utc).isoformat(),
            "token": None,
            "warning": "no token found in request",
            "raw_form": dict(request.form),
            "raw_args": dict(request.args),
        })
        # 没拿到 token 本身不是 AWS 期待的正常情况，但接口依然正常返回，方便排查
        return jsonify({"status": "no_token"}), 200

    record = {
        "received_at": datetime.now(timezone.utc).isoformat(),
        "token": token,
    }

    # ===== 调用 ResolveCustomer：用 token 换客户信息 =====
    try:
        metering_client = boto3.client("meteringmarketplace", region_name=AWS_REGION)
        resolve_resp = metering_client.resolve_customer(RegistrationToken=token)
        customer_aws_account_id = resolve_resp.get("CustomerAWSAccountId")
        product_code = resolve_resp.get("ProductCode")
        license_arn = resolve_resp.get("LicenseArn")

        record["resolve_customer"] = {
            "customer_aws_account_id": customer_aws_account_id,
            "product_code": product_code,
            "license_arn": license_arn,
        }
    except Exception as e:
        record["resolve_customer_error"] = str(e)
        _log(record)
        # 即便失败也返回 200，避免 AWS 一直重试；真实原因看日志
        return jsonify({"status": "resolve_customer_failed", "error": str(e)}), 200

    # ===== 调用 GetEntitlements：查客户的合同内容 =====
    try:
        if customer_aws_account_id and product_code:
            entitlement_client = boto3.client(
                "marketplaceentitlementservice", region_name=AWS_REGION
            )
            entitlements_resp = entitlement_client.get_entitlements(
                ProductCode=product_code,
                Filter={"CUSTOMER_AWS_ACCOUNT_ID": [customer_aws_account_id]},
            )
            record["entitlements"] = entitlements_resp.get("Entitlements", [])
    except Exception as e:
        record["get_entitlements_error"] = str(e)

    _log(record)
    return jsonify({"status": "ok"}), 200


@app.route("/", methods=["GET"])
def health_check():
    # 方便部署后用浏览器直接打开看看是不是活的
    return jsonify({"status": "running"}), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
