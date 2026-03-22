#!/usr/bin/env python3
"""
简化版注册流程演示
"""

import sys
sys.path.insert(0, '.')

from chatgpt_register_sentinel_optimized import (
    Config, ChatGPTRegister, YYDSEmailClient, 
    OAuthAuthenticator, OAuthCallbackHandler, Utils
)

def run_simple_registration():
    """运行简化版注册流程"""
    print("=" * 60)
    print("简化版 ChatGPT 注册流程")
    print("=" * 60)
    
    # 1. 加载配置
    config = Config()
    print(f"配置加载完成")
    print(f"  - 批量注册数量: {config.total_accounts}")
    print(f"  - YYDS Mail API: {config.yydsmail_api_base}")
    print(f"  - OAuth 启用: {config.enable_oauth}")
    
    # 2. 创建组件
    yyds_client = YYDSEmailClient(
        api_base=config.yydsmail_api_base,
        api_key=config.yydsmail_api_key
    )
    
    oauth_auth = OAuthAuthenticator(
        client_id=config.oauth_client_id,
        client_secret="",
        redirect_uri=config.oauth_redirect_uri,
        issuer=config.oauth_issuer
    )
    
    print("组件初始化完成")
    
    # 3. 测试YYDS Mail
    print("\n📧 测试YYDS Mail功能...")
    email_result = yyds_client.create_temp_email()
    
    if email_result:
        email, mail_token = email_result
        print(f"✅ 邮箱创建成功: {email}")
        
        # 4. 生成OAuth授权URL
        print("\n🔐 生成OAuth授权URL...")
        code_verifier, code_challenge = Utils.generate_pkce()
        auth_url = oauth_auth.generate_authorization_url(code_challenge, state=email)
        print(f"✅ 授权URL: {auth_url}")
        
        # 5. 等待用户输入回调URL
        print("\n📋 使用说明:")
        print(f"1. 复制上面的URL到浏览器")
        print(f"2. 使用邮箱 {email} 登录OpenAI")
        print(f"3. 授权成功后，复制回调URL")
        
        callback_url = input("\n请输入回调URL: ").strip()
        
        # 6. 提取授权码并交换token
        code = Utils.extract_code_from_url(callback_url)
        if code:
            print(f"✅ 授权码提取成功: {code[:20]}...")
            
            tokens = oauth_auth.exchange_authorization_code(code, code_verifier)
            if tokens:
                print(f"✅ Token交换成功！")
                print(f"   Access Token: {tokens['access_token'][:30]}...")
                print(f"   Refresh Token: {tokens['refresh_token'][:30]}...")
                
                # 7. 验证token
                if oauth_auth.validate_token(tokens['access_token']):
                    print("✅ Token验证成功！")
                    
                    # 8. 获取token详情
                    token_info = oauth_auth.get_token_info(tokens['access_token'])
                    print(f"\n📊 Token详情:")
                    print(f"   用户ID: {token_info.get('sub', 'N/A')}")
                    print(f"   邮箱: {token_info.get('email', 'N/A')}")
                    print(f"   过期时间: {token_info.get('expires_at', 'N/A')}")
                    
                    # 9. 清理邮箱
                    yyds_client.delete_email(mail_token)
                    print(f"\n🗑️ 临时邮箱已清理")
                    
                    return True
                else:
                    print("❌ Token验证失败！")
            else:
                print("❌ Token交换失败！")
        else:
            print("❌ 无法提取授权码！")
        
        # 清理邮箱
        yyds_client.delete_email(mail_token)
    else:
        print("❌ 邮箱创建失败！")
    
    return False

if __name__ == "__main__":
    print("ChatGPT 注册流程演示")
    print("注意：需要手动完成OAuth授权")
    print()
    
    success = run_simple_registration()
    
    print("\n" + "=" * 60)
    if success:
        print("🎉 注册流程完成！")
    else:
        print("❌ 注册流程失败")
    print("=" * 60)