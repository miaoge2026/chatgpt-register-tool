#!/usr/bin/env python3
"""
简化版 ChatGPT 注册流程
不包含有问题的 OAuthCallbackServer
"""

import os
import json
import uuid
import random
import string
import time
import logging
import base64
import hashlib
import secrets
import threading
import sys
from typing import Optional, Dict, List, Tuple, Any
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse, parse_qs, urlencode
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta

from curl_cffi import requests as curl_requests

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("simple_register.log", encoding="utf-8"),
    ],
)

# ================= 配置管理 =================

@dataclass
class Config:
    total_accounts: int = 3
    yydsmail_api_base: str = "https://maliapi.215.im/v1"
    yydsmail_api_key: str = "AC-0446f3789ba868fa7582fa2d"
    proxy: str = ""
    output_file: str = "registered_accounts.txt"
    enable_oauth: bool = True
    oauth_issuer: str = "https://auth.openai.com"
    oauth_client_id: str = "app_EMoamEEZ73f0CkXaXp7hrann"
    oauth_redirect_uri: str = "http://localhost:1455/auth/callback"
    ak_file: str = "ak.txt"
    rk_file: str = "rk.txt"
    token_json_dir: str = "codex_tokens"

    @classmethod
    def from_file(cls, config_path: str) -> "Config":
        config = cls()
        if os.path.exists(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    file_config = json.load(f)
                    for key, value in file_config.items():
                        if hasattr(config, key):
                            setattr(config, key, value)
            except Exception as e:
                logging.warning(f"加载配置文件失败: {e}")
        return config

# ================= 工具函数 =================

class Utils:
    @staticmethod
    def random_string(length: int = 10) -> str:
        return ''.join(random.choices(string.ascii_lowercase + string.digits, k=length))

    @staticmethod
    def random_email(domain: str = "@yyds01.site") -> str:
        return f"user{Utils.random_string(8)}{domain}"

    @staticmethod
    def generate_pkce() -> Tuple[str, str]:
        code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode("ascii")
        digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
        code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return code_verifier, code_challenge

    @staticmethod
    def extract_code_from_url(url: str) -> Optional[str]:
        if not url or "code=" not in url:
            return None
        try:
            return parse_qs(urlparse(url).query).get("code", [None])[0]
        except Exception:
            return None

    @staticmethod
    def decode_jwt_payload(token: str) -> Dict[str, Any]:
        try:
            parts = token.split(".")
            if len(parts) != 3:
                return {}
            payload = parts[1]
            padding = 4 - len(payload) % 4
            if padding != 4:
                payload += "=" * padding
            decoded = base64.urlsafe_b64decode(payload)
            return json.loads(decoded)
        except Exception:
            return {}

# ================= YYDS Mail 客户端 =================

class YYDSEmailClient:
    def __init__(self, api_base: str, api_key: str):
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self._domains_cache = []
        self._cache_lock = threading.Lock()
        self._cache_time = 0

    def _create_session(self) -> curl_requests.Session:
        session = curl_requests.Session()
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })
        if self.api_key:
            session.headers["X-API-Key"] = self.api_key
        return session

    def _get_domains(self, force_refresh: bool = False) -> List[str]:
        with self._cache_lock:
            now = time.time()
            if not force_refresh and self._domains_cache and now - self._cache_time < 300:
                return self._domains_cache

        try:
            session = self._create_session()
            resp = session.get(f"{self.api_base}/domains", timeout=15, impersonate="chrome131")
            if resp.status_code == 200:
                data = resp.json()
                domains = data if isinstance(data, list) else data.get("data", [])
                domain_names = []
                for d in domains:
                    if isinstance(d, str):
                        domain_names.append(d)
                    elif isinstance(d, dict):
                        name = d.get("domain") or d.get("name") or ""
                        if name:
                            domain_names.append(name)
                if domain_names:
                    with self._cache_lock:
                        self._domains_cache = domain_names
                        self._cache_time = time.time()
                    return domain_names
        except Exception as e:
            logging.error(f"获取域名失败: {e}")
        return []

    def create_temp_email(self) -> Optional[Tuple[str, str]]:
        domains = self._get_domains()
        if not domains:
            logging.error("无法获取域名列表")
            return None

        domain = random.choice(domains)
        chars = string.ascii_lowercase + string.digits
        prefix = "".join(random.choice(chars) for _ in range(random.randint(8, 13)))

        session = self._create_session()
        try:
            payload = {"address": prefix, "domain": domain}
            resp = session.post(
                f"{self.api_base}/accounts",
                json=payload,
                timeout=15,
                impersonate="chrome131"
            )

            if resp.status_code in [200, 201]:
                data = resp.json()
                email_data = data.get("data", data) if isinstance(data, dict) else data
                email = email_data.get("address", f"{prefix}@{domain}")
                mail_token = email_data.get("token")
                if not mail_token:
                    logging.error(f"创建邮箱成功但未返回token")
                    return None
                logging.info(f"创建邮箱成功: {email}")
                return email, mail_token
            else:
                logging.error(f"创建邮箱失败: {resp.status_code} - {resp.text[:200]}")
                return None
        except Exception as e:
            logging.error(f"创建邮箱异常: {e}")
            return None

    def delete_email(self, mail_token: str) -> bool:
        """删除邮箱（释放）"""
        try:
            session = self._create_session()
            resp = session.delete(
                f"{self.api_base}/accounts",
                headers={"Authorization": f"Bearer {mail_token}"},
                timeout=10,
                impersonate="chrome131"
            )
            return resp.status_code in [200, 204]
        except Exception as e:
            logging.error(f"删除邮箱失败: {e}")
            return False

# ================= OAuth 认证器 =================

class OAuthAuthenticator:
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str, issuer: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.issuer = issuer.rstrip("/")
        self.token_endpoint = f"{self.issuer}/oauth/token"
        self.authorize_endpoint = f"{self.issuer}/authorize"

    def generate_authorization_url(self, code_challenge: str, state: Optional[str] = None) -> str:
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openai",
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        if state:
            params["state"] = state
        return f"{self.authorize_endpoint}?{urlencode(params)}"

    def exchange_authorization_code(self, code: str, code_verifier: str) -> Optional[Dict[str, str]]:
        try:
            payload = {
                "grant_type": "authorization_code",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "redirect_uri": self.redirect_uri,
                "code_verifier": code_verifier,
            }

            session = curl_requests.Session()
            resp = session.post(
                self.token_endpoint,
                data=payload,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "application/json",
                },
                timeout=30,
            )

            if resp.status_code == 200:
                data = resp.json()
                return {
                    "access_token": data.get("access_token", ""),
                    "refresh_token": data.get("refresh_token", ""),
                    "id_token": data.get("id_token", ""),
                    "token_type": data.get("token_type", "Bearer"),
                    "expires_in": data.get("expires_in", 3600),
                }
            else:
                logging.error(f"Token交换失败: {resp.status_code} - {resp.text}")
                return None
        except Exception as e:
            logging.error(f"Token交换异常: {e}")
            return None

    def validate_token(self, access_token: str) -> bool:
        try:
            session = curl_requests.Session()
            session.headers.update({
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            })
            resp = session.get("https://api.openai.com/v1/models", timeout=15)
            return resp.status_code == 200
        except Exception as e:
            logging.error(f"Token验证异常: {e}")
            return False

    def get_token_info(self, access_token: str) -> Dict[str, Any]:
        payload = Utils.decode_jwt_payload(access_token)
        exp_timestamp = payload.get("exp")
        if isinstance(exp_timestamp, int) and exp_timestamp > 0:
            exp_dt = datetime.fromtimestamp(exp_timestamp, tz=timezone.utc)
            now = datetime.now(tz=timezone.utc)
            remaining = exp_dt - now
            payload["expires_at"] = exp_dt.isoformat()
            payload["remaining_seconds"] = int(remaining.total_seconds())
            payload["is_expired"] = remaining.total_seconds() <= 0
        return payload

# ================= 主函数 =================

def run_complete_registration():
    """运行完整的注册流程"""
    print("=" * 60)
    print("ChatGPT 完整注册流程演示")
    print("=" * 60)
    
    config = Config.from_file("config.json")
    
    # 检查配置
    if not config.yydsmail_api_key:
        print("❌ 未设置 YYDS Mail API Key")
        return False
    
    print(f"配置加载完成:")
    print(f"  - 邮箱API: {config.yydsmail_api_base}")
    print(f"  - OAuth Client: {config.oauth_client_id[:20]}...")
    
    # 创建组件
    yyds_client = YYDSEmailClient(config.yydsmail_api_base, config.yydsmail_api_key)
    oauth_auth = OAuthAuthenticator(
        config.oauth_client_id,
        "",
        config.oauth_redirect_uri,
        config.oauth_issuer
    )
    
    print("\n✅ 组件初始化完成")
    
    # 1. 创建邮箱
    print("\n📧 步骤1: 创建临时邮箱...")
    email_result = yyds_client.create_temp_email()
    
    if not email_result:
        print("❌ 邮箱创建失败")
        return False
    
    email, mail_token = email_result
    print(f"✅ 邮箱创建成功: {email}")
    
    try:
        # 2. 生成授权URL
        print("\n🔐 步骤2: 生成OAuth授权URL...")
        code_verifier, code_challenge = Utils.generate_pkce()
        auth_url = oauth_auth.generate_authorization_url(code_challenge, state=email)
        print(f"✅ 授权URL: {auth_url}")
        
        # 3. 用户操作说明
        print("\n📋 步骤3: 用户操作")
        print(f"请执行以下操作:")
        print(f"1. 复制上面的URL到浏览器")
        print(f"2. 使用邮箱 {email} 登录OpenAI")
        print(f"3. 授权成功后，复制完整的回调URL")
        
        # 非交互式环境使用模拟URL
        if os.isatty(sys.stdin.fileno()):
            callback_url = input("\n请输入回调URL: ").strip()
        else:
            print("\n⚠️ 非交互式环境，使用演示模式")
            print("注意：演示模式不会实际完成OAuth流程")
            callback_url = None
        
        # 4. 提取授权码
        print("\n🔍 步骤4: 提取授权码...")
        
        if not callback_url:
            print("⚠️ 演示模式：跳过OAuth流程")
            print("✅ 注册流程演示完成（部分功能）")
            return True
        
        code = Utils.extract_code_from_url(callback_url)
        
        if not code:
            print("❌ 无法提取授权码")
            return False
        
        print(f"✅ 授权码提取成功: {code[:20]}...")
        
        # 5. 交换token
        print("\n🔄 步骤5: 交换Token...")
        tokens = oauth_auth.exchange_authorization_code(code, code_verifier)
        
        if not tokens:
            print("❌ Token交换失败")
            return False
        
        print(f"✅ Token交换成功！")
        print(f"   Access Token: {tokens['access_token'][:30]}...")
        print(f"   Refresh Token: {tokens['refresh_token'][:30]}...")
        
        # 6. 验证token
        print("\n🔍 步骤6: 验证Token...")
        if oauth_auth.validate_token(tokens['access_token']):
            print("✅ Token验证成功！")
        else:
            print("❌ Token验证失败！")
            return False
        
        # 7. 显示token信息
        print("\n📊 步骤7: Token详细信息...")
        token_info = oauth_auth.get_token_info(tokens['access_token'])
        print(f"   用户ID: {token_info.get('sub', 'N/A')}")
        print(f"   邮箱: {token_info.get('email', 'N/A')}")
        print(f"   过期时间: {token_info.get('expires_at', 'N/A')}")
        print(f"   剩余时间: {token_info.get('remaining_seconds', 0)}秒")
        
        # 8. 保存token
        print("\n💾 步骤8: 保存Token...")
        with open(config.ak_file, "a") as f:
            f.write(f"{tokens['access_token']}\n")
        with open(config.rk_file, "a") as f:
            f.write(f"{tokens['refresh_token']}\n")
        
        # 保存JSON格式
        os.makedirs(config.token_json_dir, exist_ok=True)
        token_data = {
            "email": email,
            "access_token": tokens['access_token'],
            "refresh_token": tokens['refresh_token'],
            "id_token": tokens.get('id_token', ''),
            "created_at": datetime.now().isoformat(),
            "token_info": token_info,
        }
        with open(f"{config.token_json_dir}/{email}.json", "w") as f:
            json.dump(token_data, f, indent=2)
        
        print(f"✅ Token已保存到 {config.ak_file} 和 {config.token_json_dir}/{email}.json")
        
        return True
        
    except Exception as e:
        print(f"\n❌ 注册流程异常: {e}")
        return False
    finally:
        # 清理邮箱
        if 'mail_token' in locals():
            print(f"\n🗑️ 清理临时邮箱...")
            yyds_client.delete_email(mail_token)

def main():
    print("欢迎使用 ChatGPT 注册工具")
    print("=" * 60)
    
    success = run_complete_registration()
    
    print("\n" + "=" * 60)
    if success:
        print("🎉 注册流程完成！")
    else:
        print("❌ 注册流程失败")
    print("=" * 60)

if __name__ == "__main__":
    main()