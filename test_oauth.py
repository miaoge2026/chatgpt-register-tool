#!/usr/bin/env python3
"""
OAuth 认证模块测试脚本
"""

import sys
import json
sys.path.insert(0, '.')

from chatgpt_register_sentinel_optimized import (
    OAuthAuthenticator, 
    OAuthCallbackHandler, 
    Utils,
    Config
)

def test_oauth_flow():
    """测试OAuth完整流程"""
    print("=" * 60)
    print("OAuth 认证模块测试")
    print("=" * 60)
    
    # 1. 创建OAuth认证器
    config = Config()
    
    auth = OAuthAuthenticator(
        client_id=config.oauth_client_id,
        client_secret="",
        redirect_uri=config.oauth_redirect_uri,
        issuer=config.oauth_issuer
    )
    
    callback_handler = OAuthCallbackHandler(auth)
    
    print("✅ OAuth认证器创建成功")
    
    # 2. 生成PKCE参数
    code_verifier, code_challenge = Utils.generate_pkce()
    print(f"\n📝 PKCE参数生成成功")
    print(f"   Code Verifier: {code_verifier[:50]}...")
    print(f"   Code Challenge: {code_challenge[:50]}...")
    
    # 3. 生成授权URL
    auth_url = auth.generate_authorization_url(code_challenge)
    print(f"\n🔗 授权URL生成成功")
    print(f"   {auth_url}")
    
    # 4. 显示回调地址
    callback_url = callback_handler.start_local_server(1455)
    print(f"\n🎯 回调地址: {callback_url}")
    
    # 5. 等待用户输入（演示）
    print("\n" + "=" * 60)
    print("使用说明:")
    print("1. 复制上面的授权URL到浏览器")
    print("2. 完成OpenAI授权登录")
    print("3. 授权成功后，浏览器会跳转到回调地址")
    print("4. 复制完整的回调URL并粘贴到这里")
    print("=" * 60)
    
    try:
        # 注意：这里需要手动输入回调URL
        callback_input = input("\n请输入回调URL: ").strip()
        
        if callback_input:
            # 6. 处理回调
            code = callback_handler.handle_callback(callback_input)
            if code:
                print(f"\n✅ 授权码提取成功: {code[:20]}...")
                
                # 7. 交换token
                print("\n🔄 正在交换token...")
                tokens = auth.exchange_authorization_code(code, code_verifier)
                
                if tokens:
                    print(f"\n🎉 Token交换成功！")
                    print(f"   Access Token: {tokens['access_token'][:30]}...")
                    print(f"   Refresh Token: {tokens['refresh_token'][:30]}...")
                    print(f"   Token Type: {tokens['token_type']}")
                    print(f"   Expires In: {tokens['expires_in']}秒")
                    
                    # 8. 验证token
                    print("\n🔍 正在验证token...")
                    if auth.validate_token(tokens['access_token']):
                        print("✅ Token验证成功！")
                        
                        # 9. 获取token详情
                        token_info = auth.get_token_info(tokens['access_token'])
                        print(f"\n📊 Token详情:")
                        print(f"   用户ID: {token_info.get('sub', 'N/A')}")
                        print(f"   邮箱: {token_info.get('email', 'N/A')}")
                        print(f"   过期时间: {token_info.get('expires_at', 'N/A')}")
                        print(f"   剩余时间: {token_info.get('remaining_seconds', 0)}秒")
                        
                        return True
                    else:
                        print("❌ Token验证失败！")
                else:
                    print("❌ Token交换失败！")
            else:
                print("❌ 无法提取授权码！")
        else:
            print("⚠️ 未输入回调URL，测试结束")
            
    except KeyboardInterrupt:
        print("\n\n⚠️ 用户中断测试")
    except Exception as e:
        print(f"\n❌ 测试异常: {e}")
        import traceback
        traceback.print_exc()
    
    return False

if __name__ == "__main__":
    print("OAuth 模块功能演示")
    print("注意：完整测试需要实际OpenAI授权")
    print()
    
    success = test_oauth_flow()
    
    print("\n" + "=" * 60)
    if success:
        print("🎉 OAuth测试完成！")
    else:
        print("📋 测试结束（部分功能需要实际授权）")
    print("=" * 60)