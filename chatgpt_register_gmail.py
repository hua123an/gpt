"""
ChatGPT 批量自动注册工具 v2.0 - Gmail 版本
使用 Gmail 邮箱服务，并发自动注册 ChatGPT 账号
"""

import sys
import time
import threading
import argparse
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed

# 禁用 SSL 警告
warnings.filterwarnings('ignore', message='Unverified HTTPS request')

# 导入自定义模块
from lib.config import load_config, as_bool
from lib.gmail_client import init_gmail_client
from lib.token_manager import TokenManager
from lib.chatgpt_client import ChatGPTClient
from lib.oauth_client import OAuthClient
from lib.utils import generate_random_password, generate_random_name, generate_random_birthday


def register_one_account(idx, total, gmail_client, token_manager, oauth_client, config, max_retries=3):
    """
    注册单个账号的完整流程（带重试机制）
    
    Args:
        idx: 账号序号
        total: 总账号数
        gmail_client: Gmail 客户端
        token_manager: Token 管理器
        oauth_client: OAuth 客户端
        config: 配置字典
        max_retries: 最大重试次数
        
    Returns:
        tuple: (success, email, password, message)
    """
    tag = f"[{idx}/{total}]"
    
    for attempt in range(max_retries):
        if attempt > 0:
            print(f"\n{tag} 重试注册 (尝试 {attempt + 1}/{max_retries})...")
            time.sleep(1)
        else:
            print(f"\n{tag} 开始注册...")
        
        try:
            # 1. 使用主邮箱（每次注册用同一个邮箱，验证码会自动匹配）
            email, _ = gmail_client.create_temp_email()
            print(f"{tag} 邮箱: {email}")
            
            # 2. 生成随机密码和个人信息
            password = generate_random_password()
            first_name, last_name = generate_random_name()
            birthdate = generate_random_birthday()
            
            print(f"{tag} 密码: {password}")
            print(f"{tag} 姓名: {first_name} {last_name}")
            
            # 3. 创建 ChatGPT 客户端
            proxy = config.get("proxy", "")
            chatgpt_client = ChatGPTClient(proxy=proxy, verbose=True)
            
            # 4. 执行注册流程
            print(f"{tag} 开始注册流程...")
            success, msg = chatgpt_client.register_complete_flow(
                email, password, first_name, last_name, birthdate, gmail_client
            )
            
            if not success:
                is_tls_error = "TLS" in msg or "SSL" in msg or "curl: (35)" in msg
                if is_tls_error and attempt < max_retries - 1:
                    print(f"{tag} ⚠️ TLS 错误，准备重试: {msg}")
                    continue
                else:
                    print(f"{tag} ❌ 注册失败: {msg}")
                    return False, email, password, msg
            
            print(f"{tag} ✅ 注册成功")
            
            # 5. OAuth 登录获取 Token（如果启用）
            enable_oauth = as_bool(config.get("enable_oauth", True))
            oauth_required = as_bool(config.get("oauth_required", True))
            
            if enable_oauth:
                print(f"{tag} 开始 OAuth 登录...")
                
                oauth_client_reuse = OAuthClient(config, proxy=config.get("proxy", ""), verbose=True)
                oauth_client_reuse.session = chatgpt_client.session
                
                tokens = oauth_client_reuse.login_and_get_tokens(
                    email, password,
                    chatgpt_client.device_id,
                    chatgpt_client.ua,
                    chatgpt_client.sec_ch_ua,
                    chatgpt_client.impersonate,
                    gmail_client
                )
                
                if tokens and tokens.get("access_token"):
                    print(f"{tag} ✅ OAuth 成功")
                    token_manager.save_tokens(email, tokens)
                    
                    output_file = config.get("output_file", "registered_accounts.txt")
                    with threading.Lock():
                        with open(output_file, "a", encoding="utf-8") as f:
                            f.write(f"{email}----{password}----oauth=ok\n")
                    
                    return True, email, password, "注册成功 + OAuth 成功"
                else:
                    print(f"{tag} ⚠️ OAuth 失败")
                    if oauth_required:
                        if attempt < max_retries - 1:
                            print(f"{tag} OAuth 失败，准备重试整个流程...")
                            continue
                        return False, email, password, "OAuth 失败（必需）"
                    else:
                        output_file = config.get("output_file", "registered_accounts.txt")
                        with threading.Lock():
                            with open(output_file, "a", encoding="utf-8") as f:
                                f.write(f"{email}----{password}----oauth=failed\n")
                        return True, email, password, "注册成功（OAuth 失败）"
            else:
                output_file = config.get("output_file", "registered_accounts.txt")
                with threading.Lock():
                    with open(output_file, "a", encoding="utf-8") as f:
                        f.write(f"{email}----{password}\n")
                return True, email, password, "注册成功"
            
        except Exception as e:
            error_msg = str(e)
            is_tls_error = "TLS" in error_msg or "SSL" in error_msg or "curl: (35)" in error_msg
            
            if is_tls_error and attempt < max_retries - 1:
                print(f"{tag} ⚠️ 异常 (TLS 错误)，准备重试: {error_msg[:100]}")
                continue
            else:
                print(f"{tag} ❌ 注册失败: {e}")
                import traceback
                traceback.print_exc()
                return False, "", "", str(e)
    
    return False, "", "", "重试次数已用尽"


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='ChatGPT 批量自动注册工具 v2.0 - Gmail 版本')
    parser.add_argument('-n', '--num', type=int, default=1, help='注册账号数量（默认: 1）')
    parser.add_argument('-w', '--workers', type=int, default=1, help='并发线程数（默认: 1）')
    parser.add_argument('--no-oauth', action='store_true', help='禁用 OAuth 登录')
    args = parser.parse_args()
    
    print("=" * 60)
    print("  ChatGPT 批量自动注册工具 v2.0")
    print("  使用 Gmail 邮箱")
    print("=" * 60)
    
    config = load_config()
    
    total_accounts = args.num
    max_workers = args.workers
    if args.no_oauth:
        config['enable_oauth'] = False
    
    # 初始化 Gmail 客户端
    gmail_client = init_gmail_client(config)
    
    # 初始化 Token 管理器
    token_manager = TokenManager(config)
    
    # 初始化 OAuth 客户端
    oauth_client = OAuthClient(config, proxy=config.get("proxy", ""), verbose=True)
    
    output_file = config.get("output_file", "registered_accounts.txt")
    enable_oauth = as_bool(config.get("enable_oauth", True))
    
    print(f"\n配置信息:")
    print(f"  注册数量: {total_accounts}")
    print(f"  并发数: {max_workers}")
    print(f"  输出文件: {output_file}")
    print(f"  Gmail: {config.get('gmail_email', '')}")
    print(f"  Token 目录: {token_manager.token_dir}")
    print(f"  启用 OAuth: {enable_oauth}")
    print()
    
    success_count = 0
    failed_count = 0
    start_time = time.time()
    
    if max_workers == 1:
        for i in range(1, total_accounts + 1):
            success, email, password, msg = register_one_account(
                i, total_accounts, gmail_client, token_manager, oauth_client, config
            )
            if success:
                success_count += 1
            else:
                failed_count += 1
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = []
            for i in range(1, total_accounts + 1):
                future = executor.submit(
                    register_one_account,
                    i, total_accounts, gmail_client, token_manager, oauth_client, config
                )
                futures.append(future)
            
            for future in as_completed(futures):
                try:
                    success, email, password, msg = future.result()
                    if success:
                        success_count += 1
                    else:
                        failed_count += 1
                except Exception as e:
                    print(f"❌ 任务异常: {e}")
                    failed_count += 1
    
    end_time = time.time()
    total_time = end_time - start_time
    
    print("\n" + "=" * 60)
    print(f"注册完成！")
    print(f"  成功: {success_count}")
    print(f"  失败: {failed_count}")
    print(f"  总计: {total_accounts}")
    print(f"  总耗时: {total_time:.1f}s")
    if success_count > 0:
        print(f"  平均耗时: {total_time/total_accounts:.1f}s/账号")
    print("=" * 60)
    
    gmail_client.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n用户中断")
        sys.exit(0)
    except Exception as e:
        print(f"\n\n程序异常: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
