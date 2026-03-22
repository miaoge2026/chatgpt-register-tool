#!/usr/bin/env python3
"""
YYDS Mail 邮箱模块测试脚本
"""

import sys
sys.path.insert(0, '.')

from chatgpt_register_sentinel_optimized import YYDSEmailClient, Config

def test_yyds_mail():
    """测试YYDS Mail邮箱功能"""
    print("=" * 60)
    print("YYDS Mail 邮箱模块测试")
    print("=" * 60)
    
    config = Config()
    client = YYDSEmailClient(
        api_base=config.yydsmail_api_base,
        api_key=config.yydsmail_api_key
    )
    
    print(f"API Base: {config.yydsmail_api_base}")
    print(f"API Key: {config.yydsmail_api_key[:10]}...")
    
    # 1. 测试获取域名
    print("\n🔍 测试获取域名列表...")
    domains = client._get_domains(force_refresh=True)
    if domains:
        print(f"✅ 域名列表获取成功: {domains}")
    else:
        print("❌ 域名列表获取失败")
        return False
    
    # 2. 测试创建邮箱
    print("\n📧 测试创建临时邮箱...")
    email_result = client.create_temp_email()
    
    if email_result:
        email, mail_token = email_result
        print(f"✅ 邮箱创建成功: {email}")
        print(f"   Token: {mail_token[:20]}...")
        
        # 3. 测试获取邮件列表
        print("\n📬 测试获取邮件列表...")
        time.sleep(2)  # 等待邮件到达
        messages = client.fetch_emails(mail_token)
        print(f"✅ 邮件列表获取成功: {len(messages)} 封邮件")
        
        # 4. 测试清理邮箱
        print("\n🗑️ 测试清理邮箱...")
        if client.delete_email(mail_token):
            print("✅ 邮箱清理成功")
        else:
            print("⚠️ 邮箱清理失败")
        
        return True
    else:
        print("❌ 邮箱创建失败")
        return False

if __name__ == "__main__":
    import time
    
    print("YYDS Mail 邮箱功能测试")
    print("注意：需要有效的API key")
    print()
    
    success = test_yyds_mail()
    
    print("\n" + "=" * 60)
    if success:
        print("🎉 YYDS Mail测试完成！")
    else:
        print("❌ 测试失败")
    print("=" * 60)