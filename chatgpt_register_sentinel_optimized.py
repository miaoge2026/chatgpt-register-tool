#!/usr/bin/env python3
"""
ChatGPT 批量自动注册工具 (优化重构版)
依赖: pip install curl_cffi
功能: 使用 YYDS Mail 临时邮箱，并发自动注册 ChatGPT 账号
"""

import os
import re
import uuid
import json
import random
import string
import time
import sys
import threading
import traceback
import secrets
import hashlib
import base64
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse, parse_qs, urlencode
from dataclasses import dataclass, asdict
from typing import Optional, Dict, List, Tuple, Any
from pathlib import Path
from datetime import datetime, timezone, timedelta

from curl_cffi import requests as curl_requests

# ================= 配置管理 =================

@dataclass
class Config:
    """配置数据类"""
    total_accounts: int = 3
    yydsmail_api_base: str = "https://maliapi.215.im/v1"
    yydsmail_api_key: str = ""
    proxy: str = ""
    output_file: str = "registered_accounts.txt"
    enable_oauth: bool = True
    oauth_required: bool = True
    oauth_issuer: str = "https://auth.openai.com"
    oauth_client_id: str = "app_EMoamEEZ73f0CkXaXp7hrann"
    oauth_redirect_uri: str = "http://localhost:1455/auth/callback"
    ak_file: str = "ak.txt"
    rk_file: str = "rk.txt"
    token_json_dir: str = "codex_tokens"
    upload_api_url: str = ""
    upload_api_token: str = ""
    cpa_cleanup_enabled: bool = True

    @classmethod
    def from_file(cls, config_path: str) -> "Config":
        """从配置文件加载配置"""
        config = cls()
        if not os.path.exists(config_path):
            return config

        try:
            with open(config_path, "r", encoding="utf-8") as f:
                file_config = json.load(f)
                for key, value in file_config.items():
                    if hasattr(config, key):
                        setattr(config, key, value)
        except Exception as e:
            logging.warning(f"加载配置文件失败: {e}")

        return config

    def update_from_env(self):
        """从环境变量更新配置（优先级更高）"""
        env_mappings = {
            "YYDSMAIL_API_BASE": "yydsmail_api_base",
            "YYDSMAIL_API_KEY": "yydsmail_api_key",
            "PROXY": "proxy",
            "TOTAL_ACCOUNTS": "total_accounts",
            "ENABLE_OAUTH": "enable_oauth",
            "OAUTH_REQUIRED": "oauth_required",
            "OAUTH_ISSUER": "oauth_issuer",
            "OAUTH_CLIENT_ID": "oauth_client_id",
            "OAUTH_REDIRECT_URI": "oauth_redirect_uri",
            "AK_FILE": "ak_file",
            "RK_FILE": "rk_file",
            "TOKEN_JSON_DIR": "token_json_dir",
            "UPLOAD_API_URL": "upload_api_url",
            "UPLOAD_API_TOKEN": "upload_api_token",
        }

        for env_key, config_key in env_mappings.items():
            env_value = os.environ.get(env_key)
            if env_value is not None:
                if config_key in ["total_accounts"]:
                    setattr(self, config_key, int(env_value))
                elif config_key in ["enable_oauth", "oauth_required"]:
                    setattr(self, config_key, env_value.lower() in {"1", "true", "yes", "y", "on"})
                else:
                    setattr(self, config_key, env_value)


# ================= 日志配置 =================

def setup_logging():
    """配置日志系统"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("chatgpt_register.log", encoding="utf-8"),
        ],
    )


# ================= 工具函数 =================

class Utils:
    """通用工具类"""

    @staticmethod
    def random_string(length: int = 10) -> str:
        """生成随机字符串"""
        return ''.join(random.choices(string.ascii_lowercase + string.digits, k=length))

    @staticmethod
    def random_email(domain: str = "@yyds01.site") -> str:
        """生成随机邮箱"""
        return f"user{Utils.random_string(8)}{domain}"

    @staticmethod
    def random_delay(min_sec: float = 0.3, max_sec: float = 1.0):
        """随机延迟"""
        time.sleep(random.uniform(min_sec, max_sec))

    @staticmethod
    def make_trace_headers() -> Dict[str, str]:
        """生成追踪头"""
        trace_id = random.randint(10**17, 10**18 - 1)
        parent_id = random.randint(10**17, 10**18 - 1)
        tp = f"00-{uuid.uuid4().hex}-{format(parent_id, '016x')}-01"
        return {
            "traceparent": tp,
            "tracestate": "dd=s:1;o:rum",
            "x-datadog-origin": "rum",
            "x-datadog-sampling-priority": "1",
            "x-datadog-trace-id": str(trace_id),
            "x-datadog-parent-id": str(parent_id),
        }

    @staticmethod
    def generate_pkce() -> Tuple[str, str]:
        """生成 PKCE 参数"""
        code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode("ascii")
        digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
        code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return code_verifier, code_challenge

    @staticmethod
    def extract_code_from_url(url: str) -> Optional[str]:
        """从 URL 中提取授权码"""
        if not url or "code=" not in url:
            return None
        try:
            return parse_qs(urlparse(url).query).get("code", [None])[0]
        except Exception:
            return None

    @staticmethod
    def decode_jwt_payload(token: str) -> Dict[str, Any]:
        """解码 JWT token 的 payload"""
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


# ================= Chrome 指纹生成 =================

@dataclass
class ChromeProfile:
    """Chrome 指纹配置"""
    major: int
    impersonate: str
    build: int
    patch_range: Tuple[int, int]
    sec_ch_ua: str


class ChromeFingerprint:
    """Chrome 指纹生成器"""

    _PROFILES = [
        ChromeProfile(131, "chrome131", 6778, (69, 205), '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"'),
        ChromeProfile(133, "chrome133a", 6943, (33, 153), '"Not(A:Brand";v="99", "Google Chrome";v="133", "Chromium";v="133"'),
        ChromeProfile(136, "chrome136", 7103, (48, 175), '"Chromium";v="136", "Google Chrome";v="136", "Not.A/Brand";v="99"'),
    ]

    @classmethod
    def random_profile(cls) -> Tuple[str, int, str, str, str]:
        """生成随机 Chrome 指纹"""
        profile = random.choice(cls._PROFILES)
        major = profile.major
        build = profile.build
        patch = random.randint(*profile.patch_range)
        full_ver = f"{major}.0.{build}.{patch}"
        ua = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{full_ver} Safari/537.36"
        return profile.impersonate, major, full_ver, ua, profile.sec_ch_ua


# ================= Sentinel Token 生成器 =================

class SentinelTokenGenerator:
    """Sentinel Token 生成器（PoW 算法）"""

    MAX_ATTEMPTS = 500000
    ERROR_PREFIX = "wQ8Lk5FbGpA2NcR9dShT6gYjU7VxZ4D"

    def __init__(self, device_id: Optional[str] = None, user_agent: Optional[str] = None):
        self.device_id = device_id or str(uuid.uuid4())
        self.user_agent = user_agent or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/145.0.0.0 Safari/537.36"
        )
        self.requirements_seed = str(random.random())
        self.sid = str(uuid.uuid4())

    @staticmethod
    def _fnv1a_32(text: str) -> str:
        """FNV-1a 32位哈希算法"""
        h = 2166136261
        for ch in text:
            h ^= ord(ch)
            h = (h * 16777619) & 0xFFFFFFFF
        h ^= (h >> 16)
        h = (h * 2246822507) & 0xFFFFFFFF
        h ^= (h >> 13)
        h = (h * 3266489909) & 0xFFFFFFFF
        h ^= (h >> 16)
        h &= 0xFFFFFFFF
        return format(h, "08x")

    def _get_config(self) -> List[Any]:
        """生成配置数据"""
        now_str = time.strftime(
            "%a %b %d %Y %H:%M:%S GMT+0000 (Coordinated Universal Time)",
            time.gmtime(),
        )
        perf_now = random.uniform(1000, 50000)
        time_origin = time.time() * 1000 - perf_now
        nav_prop = random.choice([
            "vendorSub", "productSub", "vendor", "maxTouchPoints",
            "scheduling", "userActivation", "doNotTrack", "geolocation",
            "connection", "plugins", "mimeTypes", "pdfViewerEnabled",
            "webkitTemporaryStorage", "webkitPersistentStorage",
            "hardwareConcurrency", "cookieEnabled", "credentials",
            "mediaDevices", "permissions", "locks", "ink",
        ])
        nav_val = f"{nav_prop}-undefined"

        return [
            "1920x1080",
            now_str,
            4294705152,
            random.random(),
            self.user_agent,
            "https://sentinel.openai.com/sentinel/20260124ceb8/sdk.js",
            None,
            None,
            "en-US",
            "en-US,en",
            random.random(),
            nav_val,
            random.choice(["location", "implementation", "URL", "documentURI", "compatMode"]),
            random.choice(["Object", "Function", "Array", "Number", "parseFloat", "undefined"]),
            perf_now,
            self.sid,
            "",
            random.choice([4, 8, 12, 16]),
            time_origin,
        ]

    @staticmethod
    def _base64_encode(data: Any) -> str:
        """Base64 编码"""
        raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return base64.b64encode(raw).decode("ascii")

    def _run_check(self, start_time: float, seed: str, difficulty: str, config: List[Any], nonce: int) -> Optional[str]:
        """运行 PoW 检查"""
        config[3] = nonce
        config[9] = round((time.time() - start_time) * 1000)
        data = self._base64_encode(config)
        hash_hex = self._fnv1a_32(seed + data)
        diff_len = len(difficulty)
        if hash_hex[:diff_len] <= difficulty:
            return data + "~S"
        return None

    def generate_token(self, seed: Optional[str] = None, difficulty: Optional[str] = None) -> str:
        """生成 token"""
        seed = seed if seed is not None else self.requirements_seed
        difficulty = str(difficulty or "0")
        start_time = time.time()
        config = self._get_config()

        for i in range(self.MAX_ATTEMPTS):
            result = self._run_check(start_time, seed, difficulty, config, i)
            if result:
                return "gAAAAAB" + result
        return "gAAAAAB" + self.ERROR_PREFIX + self._base64_encode(str(None))

    def generate_requirements_token(self) -> str:
        """生成 requirements token"""
        config = self._get_config()
        config[3] = 1
        config[9] = round(random.uniform(5, 50))
        data = self._base64_encode(config)
        return "gAAAAAC" + data


def fetch_sentinel_challenge(
    session: curl_requests.Session,
    device_id: str,
    flow: str = "authorize_continue",
    user_agent: Optional[str] = None,
    sec_ch_ua: Optional[str] = None,
    impersonate: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """获取 sentinel 挑战"""
    generator = SentinelTokenGenerator(device_id=device_id, user_agent=user_agent)
    req_body = {
        "p": generator.generate_requirements_token(),
        "id": device_id,
        "flow": flow,
    }
    headers = {
        "Content-Type": "text/plain;charset=UTF-8",
        "Referer": "https://sentinel.openai.com/backend-api/sentinel/frame.html",
        "Origin": "https://sentinel.openai.com",
        "User-Agent": user_agent or "Mozilla/5.0",
        "sec-ch-ua": sec_ch_ua or '"Not:A-Brand";v="99", "Google Chrome";v="145", "Chromium";v="145"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    }

    kwargs = {
        "data": json.dumps(req_body),
        "headers": headers,
        "timeout": 20,
    }
    if impersonate:
        kwargs["impersonate"] = impersonate

    try:
        resp = session.post("https://sentinel.openai.com/backend-api/sentinel/req", **kwargs)
        if resp.status_code != 200:
            return None
        return resp.json()
    except Exception as e:
        logging.error(f"获取 sentinel 挑战失败: {e}")
        return None


def build_sentinel_token(
    session: curl_requests.Session,
    device_id: str,
    flow: str = "authorize_continue",
    user_agent: Optional[str] = None,
    sec_ch_ua: Optional[str] = None,
    impersonate: Optional[str] = None
) -> Optional[str]:
    """构建 sentinel token"""
    challenge = fetch_sentinel_challenge(
        session, device_id, flow, user_agent, sec_ch_ua, impersonate
    )
    if not challenge:
        return None

    c_value = challenge.get("token", "")
    if not c_value:
        return None

    pow_data = challenge.get("proofofwork") or {}
    generator = SentinelTokenGenerator(device_id=device_id, user_agent=user_agent)

    if pow_data.get("required") and pow_data.get("seed"):
        p_value = generator.generate_token(
            seed=pow_data.get("seed"),
            difficulty=pow_data.get("difficulty", "0"),
        )
    else:
        p_value = generator.generate_requirements_token()

    return json.dumps({
        "p": p_value,
        "t": "",
        "c": c_value,
        "id": device_id,
        "flow": flow,
    }, separators=(",", ":"))


# ================= 文件锁管理器 =================

class FileLockManager:
    """文件锁管理器"""

    def __init__(self):
        self._print_lock = threading.Lock()
        self._file_locks = {}
        self._lock = threading.Lock()

    def get_file_lock(self, file_path: str) -> threading.Lock:
        """获取文件锁"""
        with self._lock:
            if file_path not in self._file_locks:
                self._file_locks[file_path] = threading.Lock()
            return self._file_locks[file_path]

    def safe_print(self, message: str):
        """线程安全打印"""
        with self._print_lock:
            print(message)

    def safe_write(self, file_path: str, content: str, mode: str = "a"):
        """线程安全写入文件"""
        lock = self.get_file_lock(file_path)
        with lock:
            with open(file_path, mode, encoding="utf-8") as f:
                f.write(content)


# ================= 全局变量 =================

FILE_LOCK_MANAGER = FileLockManager()
CONFIG = Config.from_file("config.json")
CONFIG.update_from_env()


# ================= OAuth 认证模块 =================

class OAuthAuthenticator:
    """OAuth 2.0 认证处理器"""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        issuer: str = "https://auth.openai.com"
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.issuer = issuer.rstrip("/")
        self.token_endpoint = f"{self.issuer}/oauth/token"
        self.authorize_endpoint = f"{self.issuer}/authorize"

    def generate_authorization_url(
        self,
        code_challenge: str,
        state: Optional[str] = None,
        scope: str = "openai"
    ) -> str:
        """生成授权URL"""
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": scope,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        if state:
            params["state"] = state
        return f"{self.authorize_endpoint}?{urlencode(params)}"

    def exchange_authorization_code(
        self,
        code: str,
        code_verifier: str
    ) -> Optional[Dict[str, str]]:
        """交换授权码为token"""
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

    def refresh_access_token(self, refresh_token: str) -> Optional[Dict[str, str]]:
        """刷新access token"""
        try:
            payload = {
                "grant_type": "refresh_token",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": refresh_token,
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
                    "refresh_token": data.get("refresh_token", refresh_token),
                    "token_type": data.get("token_type", "Bearer"),
                    "expires_in": data.get("expires_in", 3600),
                }
            else:
                logging.error(f"Token刷新失败: {resp.status_code} - {resp.text}")
                return None

        except Exception as e:
            logging.error(f"Token刷新异常: {e}")
            return None

    def validate_token(self, access_token: str) -> bool:
        """验证token有效性"""
        try:
            session = curl_requests.Session()
            session.headers.update({
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            })

            # 调用OpenAI API验证token
            resp = session.get(
                "https://api.openai.com/v1/models",
                timeout=15,
            )

            return resp.status_code == 200

        except Exception as e:
            logging.error(f"Token验证异常: {e}")
            return False

    def get_token_info(self, access_token: str) -> Dict[str, Any]:
        """获取token详细信息"""
        payload = Utils.decode_jwt_payload(access_token)
        
        # 计算过期时间
        exp_timestamp = payload.get("exp")
        if isinstance(exp_timestamp, int) and exp_timestamp > 0:
            exp_dt = datetime.fromtimestamp(exp_timestamp, tz=timezone.utc)
            now = datetime.now(tz=timezone.utc)
            remaining = exp_dt - now
            payload["expires_at"] = exp_dt.isoformat()
            payload["remaining_seconds"] = int(remaining.total_seconds())
            payload["is_expired"] = remaining.total_seconds() <= 0
        
        return payload


class OAuthCallbackHandler:
    """OAuth 回调处理器"""

    def __init__(self, authenticator: OAuthAuthenticator):
        self.authenticator = authenticator
        self.code_cache = {}
        self.code_lock = threading.Lock()

    def handle_callback(self, callback_url: str) -> Optional[str]:
        """处理OAuth回调URL"""
        code = Utils.extract_code_from_url(callback_url)
        if not code:
            return None

        with self.code_lock:
            self.code_cache[code] = time.time()
        
        return code

    def start_local_server(self, port: int = 1455) -> str:
        """启动本地回调服务器（简化版）"""
        # 注意：这是一个简化实现，生产环境应该使用完整的Web服务器
        callback_url = f"http://localhost:{port}/auth/callback"
        
        logging.info(f"请访问以下URL完成授权：")
        logging.info(f"回调地址: {callback_url}")
        logging.info(f"请在浏览器中完成授权，然后粘贴回调URL")
        
        return callback_url

    def wait_for_callback(self, timeout: int = 300) -> Optional[str]:
        """等待回调（简化版）"""
        logging.info(f"等待授权回调...（最多等待{timeout}秒）")
        
        start_time = time.time()
        while time.time() - start_time < timeout:
            if self.code_cache:
                with self.code_lock:
                    for code, timestamp in self.code_cache.items():
                        if time.time() - timestamp < 300:  # 5分钟内有效
                            return code
                        else:
                            del self.code_cache[code]
            
            time.sleep(2)
        
        logging.error("等待回调超时")
        return None


# ================= YYDS Mail 邮箱模块 =================

class YYDSEmailClient:
    """YYDS Mail 邮箱客户端"""

    def __init__(self, api_base: str, api_key: str):
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self._domains_cache = []
        self._cache_lock = threading.Lock()
        self._cache_time = 0
        self._cache_duration = 300  # 5分钟缓存

    def _create_session(self) -> curl_requests.Session:
        """创建请求会话"""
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
        """获取可用域名列表（带缓存）"""
        with self._cache_lock:
            now = time.time()
            if (not force_refresh and 
                self._domains_cache and 
                now - self._cache_time < self._cache_duration):
                return self._domains_cache

        try:
            session = self._create_session()
            resp = session.get(
                f"{self.api_base}/domains",
                timeout=15,
                impersonate="chrome131"
            )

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
            logging.error(f"获取YYDS Mail域名失败: {e}")
        
        return []

    def create_temp_email(self) -> Optional[Tuple[str, str]]:
        """创建临时邮箱，返回 (email, mail_token)"""
        domains = self._get_domains()
        if not domains:
            logging.error("无法获取YYDS Mail可用域名")
            return None

        domain = random.choice(domains)
        chars = string.ascii_lowercase + string.digits
        length = random.randint(8, 13)
        prefix = "".join(random.choice(chars) for _ in range(length))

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
                    logging.error(f"创建邮箱成功但未返回token: {data}")
                    return None

                logging.info(f"创建临时邮箱成功: {email}")
                return email, mail_token
            else:
                logging.error(f"创建邮箱失败: {resp.status_code} - {resp.text[:200]}")
                return None

        except Exception as e:
            logging.error(f"创建临时邮箱异常: {e}")
            return None

    def fetch_emails(self, mail_token: str) -> List[Dict[str, Any]]:
        """获取邮件列表"""
        try:
            headers = {"Authorization": f"Bearer {mail_token}"}
            session = self._create_session()

            resp = session.get(
                f"{self.api_base}/messages",
                headers=headers,
                timeout=15,
                impersonate="chrome131"
            )

            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return data
                email_data = data.get("data", data)
                if isinstance(email_data, list):
                    return email_data
                return email_data.get("messages") or []
            return []
        except Exception as e:
            logging.error(f"获取邮件列表失败: {e}")
            return []

    def fetch_email_detail(self, mail_token: str, message_id: str) -> Optional[Dict[str, Any]]:
        """获取邮件详情"""
        try:
            headers = {"Authorization": f"Bearer {mail_token}"}
            session = self._create_session()

            resp = session.get(
                f"{self.api_base}/messages/{message_id}",
                headers=headers,
                timeout=15,
                impersonate="chrome131"
            )

            if resp.status_code == 200:
                data = resp.json()
                return data.get("data", data) if isinstance(data, dict) else data
        except Exception as e:
            logging.error(f"获取邮件详情失败: {e}")
        return None

    def extract_verification_code(self, content: str) -> Optional[str]:
        """从邮件内容提取6位验证码"""
        if not content:
            return None

        patterns = [
            r"Verification code:?\s*(\d{6})",
            r"code is\s*(\d{6})",
            r"代码为[:：]?\s*(\d{6})",
            r"验证码[:：]?\s*(\d{6})",
            r">\s*(\d{6})\s*<",
            r"(?<![#&])\b(\d{6})\b",
        ]

        for pattern in patterns:
            matches = re.findall(pattern, content, re.IGNORECASE)
            for code in matches:
                if code == "177010":  # 已知误判
                    continue
                return code
        return None

    def wait_for_verification_email(
        self,
        mail_token: str,
        timeout: int = 120,
        check_interval: int = 3
    ) -> Optional[str]:
        """等待并提取验证码邮件"""
        logging.info(f"等待验证码邮件 (最多 {timeout} 秒)...")
        start_time = time.time()

        while time.time() - start_time < timeout:
            messages = self.fetch_emails(mail_token)
            
            if messages:
                # 检查最新邮件
                for msg in messages[:3]:  # 检查最近的3封邮件
                    msg_id = msg.get("id")
                    if msg_id:
                        detail = self.fetch_email_detail(mail_token, msg_id)
                        if detail:
                            content = detail.get("text") or detail.get("html") or ""
                            code = self.extract_verification_code(content)
                            if code:
                                logging.info(f"✅ 验证码提取成功: {code}")
                                return code

            elapsed = int(time.time() - start_time)
            logging.info(f"等待中... ({elapsed}s/{timeout}s)")
            time.sleep(check_interval)

        logging.error(f"等待验证码超时 ({timeout}秒)")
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


# ================= 主注册类 =================

class ChatGPTRegister:
    """ChatGPT 注册器"""

    def __init__(self, config: Config):
        self.config = config
        self.session = curl_requests.Session()
        if config.proxy:
            self.session.proxies = {"http": config.proxy, "https": config.proxy}
        
        # 初始化OAuth认证器
        self.oauth_auth = OAuthAuthenticator(
            client_id=config.oauth_client_id,
            client_secret="",  # OpenAI通常不需要client_secret
            redirect_uri=config.oauth_redirect_uri,
            issuer=config.oauth_issuer
        )
        self.oauth_callback = OAuthCallbackHandler(self.oauth_auth)
        
        # 初始化YYDS Mail客户端
        self.yyds_client = YYDSEmailClient(
            api_base=config.yydsmail_api_base,
            api_key=config.yydsmail_api_key
        )

    def register_account(self, index: int) -> bool:
        """注册单个账号"""
        try:
            logging.info(f"开始注册账号 {index + 1}/{self.config.total_accounts}")
            
            # 1. 获取临时邮箱
            email = self._get_temp_email()
            if not email:
                logging.error(f"账号 {index + 1}: 获取临时邮箱失败")
                return False

            # 2. 生成 Chrome 指纹
            impersonate, major, full_ver, user_agent, sec_ch_ua = ChromeFingerprint.random_profile()

            # 3. 执行注册流程
            if not self._perform_registration(email, user_agent, sec_ch_ua, impersonate):
                logging.error(f"账号 {index + 1}: 注册流程失败")
                return False

            logging.info(f"账号 {index + 1}: 注册成功 - {email}")
            return True

        except Exception as e:
            logging.error(f"账号 {index + 1}: 注册异常 - {e}")
            logging.debug(traceback.format_exc())
            return False

    def register_account(self, index: int) -> bool:
        """注册单个账号（完整流程）"""
        email = None
        mail_token = None
        
        try:
            logging.info(f"开始注册账号 {index + 1}/{self.config.total_accounts}")
            
            # 1. 创建临时邮箱
            email_result = self.yyds_client.create_temp_email()
            if not email_result:
                logging.error(f"账号 {index + 1}: 创建临时邮箱失败")
                return False
            
            email, mail_token = email_result
            logging.info(f"账号 {index + 1}: 邮箱创建成功 - {email}")
            
            # 2. 生成 Chrome 指纹
            impersonate, major, full_ver, user_agent, sec_ch_ua = ChromeFingerprint.random_profile()
            
            # 3. 执行注册流程（包含验证码）
            if not self._perform_full_registration(email, mail_token, user_agent, sec_ch_ua, impersonate):
                logging.error(f"账号 {index + 1}: 注册流程失败")
                return False
            
            logging.info(f"账号 {index + 1}: 注册成功 - {email}")
            return True

        except Exception as e:
            logging.error(f"账号 {index + 1}: 注册异常 - {e}")
            logging.debug(traceback.format_exc())
            return False
        finally:
            # 清理临时邮箱
            if mail_token:
                self.yyds_client.delete_email(mail_token)
                logging.info(f"账号 {index + 1}: 临时邮箱已清理")

    def _perform_full_registration(
        self,
        email: str,
        mail_token: str,
        user_agent: str,
        sec_ch_ua: str,
        impersonate: str
    ) -> bool:
        """执行完整注册流程（包含验证码）"""
        try:
            # 1. 生成设备ID
            device_id = str(uuid.uuid4())
            
            # 2. 获取 sentinel token
            sentinel_token = build_sentinel_token(
                self.session,
                device_id,
                user_agent=user_agent,
                sec_ch_ua=sec_ch_ua,
                impersonate=impersonate
            )
            if not sentinel_token:
                logging.error("获取 sentinel token 失败")
                return False

            # 3. OAuth 认证流程
            if self.config.enable_oauth:
                tokens = self._perform_oauth_flow_with_verification(
                    email, mail_token, sentinel_token, user_agent, sec_ch_ua
                )
                if not tokens:
                    logging.error("OAuth 认证失败")
                    return False

                # 4. 保存 tokens
                self._save_tokens(email, tokens)

            return True

        except Exception as e:
            logging.error(f"注册流程异常: {e}")
            return False

    def _perform_oauth_flow_with_verification(
        self,
        email: str,
        mail_token: str,
        sentinel_token: str,
        user_agent: str,
        sec_ch_ua: str
    ) -> Optional[Dict[str, str]]:
        """执行OAuth流程（包含邮箱验证）- 手动模式"""
        try:
            # 1. 生成PKCE参数
            code_verifier, code_challenge = Utils.generate_pkce()
            
            # 2. 生成授权URL
            auth_url = self.oauth_auth.generate_authorization_url(
                code_challenge=code_challenge,
                state=email  # 使用email作为state
            )
            
            logging.info(f"OAuth 授权 URL: {auth_url}")
            logging.info(f"请在浏览器中访问上述URL完成授权")
            
            # 3. 等待用户输入回调URL
            callback_url = input("请输入回调URL: ").strip()
            
            # 4. 处理回调，提取授权码
            code = Utils.extract_code_from_url(callback_url)
            if not code:
                logging.error("无法从回调URL中提取授权码")
                return None
            
            # 5. 交换token
            tokens = self.oauth_auth.exchange_authorization_code(
                code=code,
                code_verifier=code_verifier
            )
            
            if tokens:
                # 6. 验证token
                if self.oauth_auth.validate_token(tokens["access_token"]):
                    logging.info("OAuth token 验证成功")
                    return tokens
                else:
                    logging.error("OAuth token 验证失败")
                    return None
            else:
                logging.error("OAuth token 交换失败")
                return None

        except Exception as e:
            logging.error(f"OAuth 流程异常: {e}")
            return None

    def _perform_oauth_flow_auto(
        self,
        email: str,
        mail_token: str,
        sentinel_token: str,
        user_agent: str,
        sec_ch_ua: str,
        callback_server: OAuthCallbackServer
    ) -> Optional[Dict[str, str]]:
        """执行OAuth流程（自动模式，使用回调服务器）"""
        try:
            # 1. 生成PKCE参数
            code_verifier, code_challenge = Utils.generate_pkce()
            
            # 2. 生成授权URL
            auth_url = self.oauth_auth.generate_authorization_url(
                code_challenge=code_challenge,
                state=email  # 使用email作为state
            )
            
            logging.info(f"OAuth 授权 URL: {auth_url}")
            logging.info(f"请在浏览器中访问上述URL完成授权（自动接收回调）")
            
            # 3. 打开浏览器（可选）
            try:
                import webbrowser
                webbrowser.open(auth_url)
                logging.info("已在浏览器中打开授权页面")
            except Exception:
                logging.info("请手动在浏览器中访问授权URL")
            
            # 4. 等待回调服务器接收授权码
            code = callback_server.wait_for_code(timeout=300)
            if not code:
                logging.error("等待回调超时")
                return None
            
            # 5. 交换token
            tokens = self.oauth_auth.exchange_authorization_code(
                code=code,
                code_verifier=code_verifier
            )
            
            if tokens:
                # 6. 验证token
                if self.oauth_auth.validate_token(tokens["access_token"]):
                    logging.info("OAuth token 验证成功")
                    return tokens
                else:
                    logging.error("OAuth token 验证失败")
                    return None
            else:
                logging.error("OAuth token 交换失败")
                return None

        except Exception as e:
            logging.error(f"OAuth 流程异常: {e}")
            return None

    def register_account_auto(
        self,
        index: int,
        callback_server: OAuthCallbackServer
    ) -> bool:
        """注册单个账号（自动模式，使用回调服务器）"""
        email = None
        mail_token = None
        
        try:
            logging.info(f"开始注册账号 {index + 1}/{self.config.total_accounts}（自动模式）")
            
            # 1. 创建临时邮箱
            email_result = self.yyds_client.create_temp_email()
            if not email_result:
                logging.error(f"账号 {index + 1}: 创建临时邮箱失败")
                return False
            
            email, mail_token = email_result
            logging.info(f"账号 {index + 1}: 邮箱创建成功 - {email}")
            
            # 2. 生成 Chrome 指纹
            impersonate, major, full_ver, user_agent, sec_ch_ua = ChromeFingerprint.random_profile()
            
            # 3. 执行注册流程（包含验证码）
            if not self._perform_full_registration_auto(
                email, mail_token, user_agent, sec_ch_ua, impersonate, callback_server
            ):
                logging.error(f"账号 {index + 1}: 注册流程失败")
                return False
            
            logging.info(f"账号 {index + 1}: 注册成功 - {email}")
            return True

        except Exception as e:
            logging.error(f"账号 {index + 1}: 注册异常 - {e}")
            logging.debug(traceback.format_exc())
            return False
        finally:
            # 清理临时邮箱
            if mail_token:
                self.yyds_client.delete_email(mail_token)
                logging.info(f"账号 {index + 1}: 临时邮箱已清理")

    def _perform_full_registration_auto(
        self,
        email: str,
        mail_token: str,
        user_agent: str,
        sec_ch_ua: str,
        impersonate: str,
        callback_server: OAuthCallbackServer
    ) -> bool:
        """执行完整注册流程（自动模式）"""
        try:
            # 1. 生成设备ID
            device_id = str(uuid.uuid4())
            
            # 2. 获取 sentinel token
            sentinel_token = build_sentinel_token(
                self.session,
                device_id,
                user_agent=user_agent,
                sec_ch_ua=sec_ch_ua,
                impersonate=impersonate
            )
            if not sentinel_token:
                logging.error("获取 sentinel token 失败")
                return False

            # 3. OAuth 认证流程（自动模式）
            if self.config.enable_oauth:
                tokens = self._perform_oauth_flow_auto(
                    email, mail_token, sentinel_token, user_agent, sec_ch_ua, callback_server
                )
                if not tokens:
                    logging.error("OAuth 认证失败")
                    return False

                # 4. 保存 tokens
                self._save_tokens(email, tokens)

            return True

        except Exception as e:
            logging.error(f"注册流程异常: {e}")
            return False

    def _perform_oauth_flow(
        self,
        email: str,
        sentinel_token: str,
        user_agent: str,
        sec_ch_ua: str
    ) -> Optional[Dict[str, str]]:
        """执行 OAuth 流程"""
        try:
            # 1. 生成PKCE参数
            code_verifier, code_challenge = Utils.generate_pkce()
            
            # 2. 生成授权URL
            auth_url = self.oauth_auth.generate_authorization_url(
                code_challenge=code_challenge,
                state=email  # 使用email作为state
            )
            
            logging.info(f"OAuth 授权 URL: {auth_url}")
            
            # 3. 这里应该实际访问授权URL并获取回调
            # 简化版：直接提示用户访问URL
            logging.info(f"请在浏览器中访问上述URL完成授权")
            logging.info(f"授权完成后，请将回调URL粘贴到这里")
            
            # 4. 等待用户输入回调URL（简化实现）
            callback_url = input("请输入回调URL: ").strip()
            
            # 5. 从回调URL中提取授权码
            code = Utils.extract_code_from_url(callback_url)
            if not code:
                logging.error("无法从回调URL中提取授权码")
                return None
            
            # 6. 交换token
            tokens = self.oauth_auth.exchange_authorization_code(
                code=code,
                code_verifier=code_verifier
            )
            
            if tokens:
                # 7. 验证token
                if self.oauth_auth.validate_token(tokens["access_token"]):
                    logging.info("OAuth token 验证成功")
                    return tokens
                else:
                    logging.error("OAuth token 验证失败")
                    return None
            else:
                logging.error("OAuth token 交换失败")
                return None

        except Exception as e:
            logging.error(f"OAuth 流程异常: {e}")
            return None

    def _save_tokens(self, email: str, tokens: Dict[str, str]):
        """保存 tokens"""
        access_token = tokens.get("access_token", "")
        refresh_token = tokens.get("refresh_token", "")
        id_token = tokens.get("id_token", "")

        if access_token:
            FILE_LOCK_MANAGER.safe_write(self.config.ak_file, f"{access_token}\n")

        if refresh_token:
            FILE_LOCK_MANAGER.safe_write(self.config.rk_file, f"{refresh_token}\n")

        if access_token:
            self._save_token_json(email, tokens)

    def _save_token_json(self, email: str, tokens: Dict[str, str]):
        """保存 token JSON 文件"""
        # 获取token详细信息
        token_info = self.oauth_auth.get_token_info(tokens.get("access_token", ""))
        
        account_id = token_info.get("sub", "")
        exp_timestamp = token_info.get("exp")
        
        expired_str = ""
        if isinstance(exp_timestamp, int) and exp_timestamp > 0:
            exp_dt = datetime.fromtimestamp(exp_timestamp, tz=timezone(timedelta(hours=8)))
            expired_str = exp_dt.strftime("%Y-%m-%dT%H:%M:%S+08:00")

        now = datetime.now(tz=timezone(timedelta(hours=8)))

        token_data = {
            "type": "codex",
            "email": email,
            "expired": expired_str,
            "id_token": tokens.get("id_token", ""),
            "account_id": account_id,
            "access_token": tokens.get("access_token", ""),
            "last_refresh": now.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "refresh_token": tokens.get("refresh_token", ""),
            "token_info": token_info,
        }

        base_dir = os.path.dirname(os.path.abspath(__file__))
        token_dir = self.config.token_json_dir
        if not os.path.isabs(token_dir):
            token_dir = os.path.join(base_dir, token_dir)
        
        os.makedirs(token_dir, exist_ok=True)
        token_path = os.path.join(token_dir, f"{email}.json")

        with open(token_path, "w", encoding="utf-8") as f:
            json.dump(token_data, f, ensure_ascii=False, indent=2)


# ================= HTTP 回调服务器 =================

class OAuthCallbackServer:
    """OAuth 回调服务器"""

    def __init__(self, port: int = 1455):
        self.port = port
        self.callback_url = f"http://localhost:{port}/auth/callback"
        self.code_received = threading.Event()
        self.received_code = None
        self.server = None
        self.server_thread = None

    def handle_callback(self, environ, start_response):
        """处理回调请求"""
        try:
            # 解析查询参数
            from urllib.parse import parse_qs, urlparse
            query_string = environ.get('QUERY_STRING', '')
            params = parse_qs(query_string)
            
            code = params.get('code', [None])[0]
            state = params.get('state', [None])[0]
            error = params.get('error', [None])[0]

            if error:
                logging.error(f"OAuth 授权错误: {error}")
                response_body = f"授权失败: {error}".encode('utf-8')
                status = '400 Bad Request'
            elif code:
                logging.info(f"✅ 收到 OAuth 授权码: {code[:20]}...")
                logging.info(f"状态参数: {state}")
                self.received_code = code
                self.code_received.set()
                
                response_body = f"授权成功！授权码已接收。可以关闭此页面。".encode('utf-8')
                status = '200 OK'
            else:
                response_body = "无效的回调参数".encode('utf-8')
                status = '400 Bad Request'

            response_headers = [
                ('Content-Type', 'text/html; charset=utf-8'),
                ('Content-Length', str(len(response_body)))
            ]
            start_response(status, response_headers)
            return [response_body]

        except Exception as e:
            logging.error(f"处理回调异常: {e}")
            response_body = f"服务器错误: {str(e)}".encode('utf-8')
            status = '500 Internal Server Error'
            response_headers = [
                ('Content-Type', 'text/html; charset=utf-8'),
                ('Content-Length', str(len(response_body)))
            ]
            start_response(status, response_headers)
            return [response_body]

    def start(self):
        """启动服务器"""
        try:
            from wsgiref.simple_server import make_server
            self.server = make_server('localhost', self.port, self.handle_callback)
            logging.info(f"✅ OAuth 回调服务器已启动: {self.callback_url}")
            logging.info(f"请在浏览器中完成授权，回调将自动接收")
            return True
        except Exception as e:
            logging.error(f"启动回调服务器失败: {e}")
            return False

    def wait_for_code(self, timeout: int = 300) -> Optional[str]:
        """等待授权码"""
        logging.info(f"等待 OAuth 回调...（最多等待{timeout}秒）")
        
        if not self.code_received.wait(timeout):
            logging.error("等待回调超时")
            return None
        
        return self.received_code

    def stop(self):
        """停止服务器"""
        if self.server:
            try:
                self.server.server_close()
                logging.info("OAuth 回调服务器已停止")
            except Exception as e:
                logging.error(f"停止服务器异常: {e}")


# ================= 主函数 =================

def main():
    """主函数"""
    setup_logging()
    
    logging.info("=" * 60)
    logging.info("ChatGPT 批量自动注册工具 (优化重构版)")
    logging.info("=" * 60)
    
    # 检查配置
    if not CONFIG.yydsmail_api_key:
        logging.warning("未设置 YYDSMAIL_API_KEY，请在 config.json 中设置或设置环境变量")
        return
    
    # 创建注册器
    register = ChatGPTRegister(CONFIG)
    
    # 启动回调服务器
    callback_server = OAuthCallbackServer(port=1455)
    if not callback_server.start():
        logging.error("无法启动回调服务器，使用手动模式")
        use_manual_mode = True
    else:
        use_manual_mode = False
    
    try:
        # 并发注册
        logging.info(f"开始批量注册 {CONFIG.total_accounts} 个账号")
        
        success_count = 0
        with ThreadPoolExecutor(max_workers=5) as executor:
            future_to_index = {}
            
            for i in range(CONFIG.total_accounts):
                if use_manual_mode:
                    # 手动模式：每个账号需要手动输入回调URL
                    future = executor.submit(register.register_account, i)
                else:
                    # 自动模式：使用回调服务器
                    future = executor.submit(register.register_account_auto, i, callback_server)
                
                future_to_index[future] = i
            
            for future in as_completed(future_to_index):
                index = future_to_index[future]
                try:
                    if future.result():
                        success_count += 1
                except Exception as e:
                    logging.error(f"账号 {index + 1}: 执行异常 - {e}")
        
        logging.info("=" * 60)
        logging.info(f"注册完成: 成功 {success_count}/{CONFIG.total_accounts}")
        logging.info("=" * 60)
        
    finally:
        # 停止回调服务器
        if not use_manual_mode:
            callback_server.stop()
    
    # 上传到 CPA（如果配置）
    if CONFIG.upload_api_url and CONFIG.cpa_cleanup_enabled:
        upload_all_tokens_to_cpa()


def upload_all_tokens_to_cpa():
    """批量上传 tokens 到 CPA"""
    if not CONFIG.upload_api_url:
        logging.warning("未配置 upload_api_url，跳过 CPA 上传")
        return

    base_dir = os.path.dirname(os.path.abspath(__file__))
    token_dir = CONFIG.token_json_dir
    if not os.path.isabs(token_dir):
        token_dir = os.path.join(base_dir, token_dir)

    if not os.path.isdir(token_dir):
        logging.warning(f"codex_tokens 目录不存在: {token_dir}")
        return

    json_files = [f for f in os.listdir(token_dir) if f.endswith(".json")]
    if not json_files:
        logging.warning("codex_tokens 目录下没有 JSON 文件")
        return

    logging.info("=" * 60)
    logging.info(f"开始上传 {len(json_files)} 个账号到 CPA 管理平台")
    logging.info("=" * 60)

    uploaded = 0
    failed = 0
    
    for filename in json_files:
        filepath = os.path.join(token_dir, filename)
        if upload_token_json(filepath):
            try:
                os.remove(filepath)
                logging.info(f"已删除本地文件: {filename}")
            except Exception as e:
                logging.warning(f"删除文件失败 {filename}: {e}")
            uploaded += 1
        else:
            failed += 1

    logging.info(f"上传完成: 成功 {uploaded} 个, 失败 {failed} 个")
    logging.info("=" * 60)


def upload_token_json(filepath: str) -> bool:
    """上传单个 token JSON 文件"""
    try:
        from curl_cffi import CurlMime
        filename = os.path.basename(filepath)
        mp = CurlMime()
        mp.addpart(
            name="file",
            content_type="application/json",
            filename=filename,
            local_path=filepath
        )
        
        session = curl_requests.Session()
        if CONFIG.proxy:
            session.proxies = {"http": CONFIG.proxy, "https": CONFIG.proxy}
            
        resp = session.post(
            CONFIG.upload_api_url,
            multipart=mp,
            headers={"Authorization": f"Bearer {CONFIG.upload_api_token}"},
            verify=False,
            timeout=30
        )
        
        if resp.status_code == 200:
            logging.info(f"✅ {filename} 已上传到 CPA 管理平台")
            return True
        else:
            logging.error(f"❌ {filename} 上传失败: {resp.status_code} - {resp.text[:200]}")
            return False
    except Exception as e:
        logging.error(f"❌ {os.path.basename(filepath)} 上传异常: {e}")
        return False
    finally:
        if 'mp' in locals():
            mp.close()


if __name__ == "__main__":
    main()