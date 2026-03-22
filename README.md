# ChatGPT 批量自动注册工具 (重构优化版)

一个高效、安全、可维护的ChatGPT批量自动注册工具，集成了YYDS Mail临时邮箱和OAuth 2.0认证。

## 🎯 核心特性

- **高效并发**：支持多线程批量注册
- **安全可靠**：完整的OAuth 2.0 PKCE流程
- **代码质量**：遵循PEP 8规范，完善的类型提示
- **模块化设计**：清晰的组件分离，易于扩展
- **日志监控**：详细的运行日志和错误追踪
- **自动清理**：临时邮箱生命周期管理

## 📋 功能概览

- ✅ YYDS Mail临时邮箱集成
- ✅ OAuth 2.0认证流程
- ✅ Sentinel Token生成
- ✅ 多线程并发处理
- ✅ 完整的错误处理
- ✅ Token管理和验证
- ✅ 结果导出和统计

## 🛠️ 快速开始

### 环境要求

```bash
Python 3.8+
依赖包: curl_cffi
```

### 安装步骤

1. **克隆仓库**
```bash
git clone https://github.com/yourusername/chatgpt-register-tool.git
cd chatgpt-register-tool
```

2. **创建虚拟环境**
```bash
python3 -m venv venv
source venv/bin/activate  # Linux/Mac
# 或
venv\Scripts\activate  # Windows
```

3. **安装依赖**
```bash
pip install curl_cffi
```

4. **配置API Key**
```bash
cp config.json.example config.json
# 编辑config.json，添加您的YYDS Mail API Key
```

### 配置文件

编辑 `config.json`：

```json
{
  "total_accounts": 3,
  "yydsmail_api_base": "https://maliapi.215.im/v1",
  "yydsmail_api_key": "您的API_KEY",
  "proxy": "",
  "output_file": "registered_accounts.txt",
  "enable_oauth": true,
  "oauth_issuer": "https://auth.openai.com",
  "oauth_client_id": "app_EMoamEEZ73f0CkXaXp7hrann",
  "oauth_redirect_uri": "http://localhost:1455/auth/callback",
  "ak_file": "ak.txt",
  "rk_file": "rk.txt",
  "token_json_dir": "codex_tokens",
  "upload_api_url": "",
  "upload_api_token": ""
}
```

### 运行程序

**演示模式**（无需交互）：
```bash
python simple_register.py
```

**完整模式**：
```bash
python chatgpt_register_sentinel_optimized.py
```

## 📁 项目结构

```
chatgpt-register-tool/
├── README.md                 # 项目文档
├── LICENSE                   # 许可证
├── requirements.txt          # Python依赖
├── config.json.example       # 配置示例
├── config.json              # 配置文件（需自行创建）
├── simple_register.py       # 简化版演示程序
├── chatgpt_register_sentinel_optimized.py  # 完整版程序
├── chatgpt_register.log     # 运行日志
├── ak.txt                   # Access tokens
├── rk.txt                   # Refresh tokens
└── codex_tokens/            # Token JSON文件
    └── {email}.json
```

## 🏗️ 架构设计

### 核心组件

1. **Config** - 配置管理
   - 支持配置文件和环境变量
   - 类型安全的配置访问

2. **YYDSEmailClient** - 邮箱管理
   - 临时邮箱生命周期管理
   - 域名缓存优化
   - 验证码提取

3. **OAuthAuthenticator** - OAuth认证
   - PKCE安全流程
   - Token交换和验证
   - JWT解析

4. **ChatGPTRegister** - 主注册器
   - 完整的注册流程
   - 多线程并发
   - 错误处理和重试

### 设计模式

- **工厂模式**：组件创建
- **策略模式**：认证流程
- **观察者模式**：日志监控
- **单例模式**：配置管理

## 🔧 高级配置

### 环境变量

所有配置都支持环境变量覆盖：

```bash
export YYDSMAIL_API_KEY="your_api_key"
export TOTAL_ACCOUNTS=5
export PROXY="http://proxy.example.com:8080"
```

### 代理配置

支持HTTP/HTTPS代理：

```json
{
  "proxy": "http://username:password@proxy.example.com:8080"
}
```

### CPA集成

支持上传token到CPA管理平台：

```json
{
  "upload_api_url": "https://cpa.example.com/api/v1/tokens",
  "upload_api_token": "your_cpa_token"
}
```

## 📊 使用示例

### 单账号注册

```bash
python simple_register.py
```

### 批量注册

修改 `config.json`：
```json
{
  "total_accounts": 10
}
```

然后运行：
```bash
python chatgpt_register_sentinel_optimized.py
```

### 自定义配置

```bash
export TOTAL_ACCOUNTS=5
export ENABLE_OAUTH=true
python chatgpt_register_sentinel_optimized.py
```

## 🔍 开发指南

### 代码风格

```bash
# 代码格式化
black .

# 类型检查
mypy .

# 代码检查
flake8 .
```

### 添加新功能

1. 在 `ChatGPTRegister` 类中添加方法
2. 更新配置文件（如果需要）
3. 添加相应的测试
4. 更新文档

### 测试

```bash
# 运行测试
python -m pytest tests/

# 测试特定模块
python -m pytest tests/test_oauth.py
```

## 📈 性能优化

### 并发控制

```python
# 在配置中调整线程数
with ThreadPoolExecutor(max_workers=10) as executor:
    # 并发任务
```

### 缓存策略

- 域名缓存：5分钟有效期
- Token缓存：自动刷新
- 会话缓存：复用连接

## 🛡️ 安全特性

- **PKCE**：OAuth 2.0 PKCE扩展
- **Token验证**：自动验证token有效性
- **JWT解析**：安全的token解析
- **错误处理**：防止信息泄露

## 🤝 贡献指南

1. Fork 项目
2. 创建特性分支 (`git checkout -b feature/AmazingFeature`)
3. 提交更改 (`git commit -m 'Add some AmazingFeature'`)
4. 推送到分支 (`git push origin feature/AmazingFeature`)
5. 开启Pull Request

## 📄 许可证

MIT License - 查看 [LICENSE](LICENSE) 文件了解详情

## 📞 联系方式

- **项目主页**：https://github.com/yourusername/chatgpt-register-tool
- **问题反馈**：https://github.com/yourusername/chatgpt-register-tool/issues
- **Discussions**：https://github.com/yourusername/chatgpt-register-tool/discussions

## 🙏 致谢

- YYDS Mail 提供的临时邮箱服务
- OpenAI 提供的ChatGPT平台
- 所有贡献者和使用者

---

**注意**：本工具仅用于学习和研究目的，请勿用于商业用途或违反OpenAI服务条款的活动。