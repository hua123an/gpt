"""
邮箱客户端模块 - 支持自定义域名邮箱 + Gmail 收验证码
使用自定义域名的邮箱地址，通过 Gmail IMAP 接收验证邮件
"""

import sys
import time
import random
import string
import re
import imaplib
from email import message_from_bytes


class EmailClient:
    """邮箱客户端 - 自定义域名邮箱 + Gmail 转发"""
    
    def __init__(self, gmail_email, gmail_app_password, email_domain, proxy=None):
        """
        初始化邮箱客户端
        
        Args:
            gmail_email: Gmail 地址（用于接收验证码）
            gmail_app_password: Gmail App Password
            email_domain: 自定义域名
            proxy: 代理地址（可选）
        """
        self.gmail_email = gmail_email
        self.gmail_app_password = gmail_app_password
        self.email_domain = email_domain
        self.proxy = proxy
        self.connection = None
        self.current_email = None
    
    def connect(self):
        """连接到 Gmail IMAP"""
        try:
            self.connection = imaplib.IMAP4_SSL('imap.gmail.com', 993)
            self.connection.login(self.gmail_email, self.gmail_app_password)
            print(f"✅ Gmail 连接成功: {self.gmail_email}")
            return True
        except Exception as e:
            print(f"❌ Gmail 连接失败: {e}")
            return False
    
    def create_temp_email(self):
        """
        创建自定义域名的临时邮箱
        
        Returns:
            tuple: (email, email) - 邮箱地址
        """
        prefix_length = random.randint(6, 10)
        prefix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=prefix_length))
        email = f"{prefix}@{self.email_domain}"
        self.current_email = email
        return email, email
    
    def fetch_emails(self, email, subject_contains=None, from_contains=None, timeout=5):
        """
        获取邮件列表
        
        Args:
            email: 邮箱地址
            subject_contains: 主题包含关键字
            from_contains: 发件人包含关键字
            timeout: 超时时间（秒）
            
        Returns:
            list: 邮件列表
        """
        if not self.connection:
            return []
        
        try:
            status, _ = self.connection.select('INBOX')
            if status != 'OK':
                return []
            
            search_criteria = ['UNSEEN']
            
            if from_contains:
                search_criteria.append(f'FROM "{from_contains}"')
            if subject_contains:
                search_criteria.append(f'SUBJECT "{subject_contains}"')
            
            status, message_ids = self.connection.search(None, *search_criteria)
            if status != 'OK':
                return []
            
            email_ids = message_ids[0].split()
            if not email_ids:
                return []
            
            emails = []
            for email_id in email_ids[-20:]:
                status, msg_data = self.connection.fetch(email_id, '(RFC822)')
                if status == 'OK':
                    msg = message_from_bytes(msg_data[0][1])
                    
                    subject = msg.get('Subject', '')
                    from_addr = msg.get('From', '')
                    content = ""
                    
                    if msg.is_multipart():
                        for part in msg.walk():
                            content_type = part.get_content_type()
                            if content_type == 'text/plain':
                                try:
                                    content = part.get_content()
                                    break
                                except:
                                    pass
                    else:
                        try:
                            content = msg.get_content()
                        except:
                            content = str(msg)
                    
                    emails.append({
                        'subject': subject,
                        'from': from_addr,
                        'content': content,
                        'emailId': email_id.decode() if isinstance(email_id, bytes) else email_id
                    })
            
            return emails
            
        except Exception as e:
            print(f"⚠️ 获取邮件失败: {e}")
            return []
    
    def extract_verification_code(self, content):
        """从邮件内容提取6位验证码"""
        if not content:
            return None
        
        # Print first 500 chars of content for debugging
        print(f"  [DEBUG] Email content (first 500 chars): {content[:500]}", flush=True)
        
        patterns = [
            r"code is\s*(\d{6})",
            r"Your ChatGPT code is\s*(\d{6})",
            r"Verification code:?\s*(\d{6})",
            r"代码为[:：]?\s*(\d{6})",
            r"验证码[:：]?\s*(\d{6})",
            r">\s*(\d{6})\s*<",
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, content, re.IGNORECASE)
            for code in matches:
                if code in ["000000", "111111", "123456", "177010"]:
                    continue
                print(f"  [DEBUG] Matched pattern '{pattern}': {code}", flush=True)
                return code
        
        all_matches = re.findall(r"\b(\d{6})\b", content)
        print(f"  [DEBUG] All 6-digit numbers found: {all_matches}", flush=True)
        for code in all_matches:
            if code in ["000000", "111111", "123456", "177010"]:
                continue
            return code
        
        return None
    
    def wait_for_verification_code(self, email, timeout=90, exclude_codes=None):
        """
        等待验证邮件并提取验证码
        
        Args:
            email: 邮箱地址
            timeout: 超时时间（秒）
            exclude_codes: 要排除的验证码集合
            
        Returns:
            str: 验证码，失败返回 None
        """
        if exclude_codes is None:
            exclude_codes = set()
        
        if not hasattr(self, '_used_codes'):
            self._used_codes = set()
        all_exclude_codes = exclude_codes | self._used_codes
        
        print(f"  ⏳ 等待验证码 (最大 {timeout}s)...")
        
        start = time.time()
        last_subjects = set()
        
        search_terms = [
            ('OpenAI', 'verification'),
            ('ChatGPT', 'verify'),
            ('Google', 'Gmail'),
            ('no-reply', 'verification'),
            ('OpenAI', 'verify'),
            ('chatgpt', 'code'),
            ('OpenAI', 'code'),
        ]
        
        checked_count = 0
        while time.time() - start < timeout:
            for from_kw, subject_kw in search_terms:
                emails = self.fetch_emails(email, subject_contains=subject_kw, from_contains=from_kw)
                
                for item in emails:
                    if not isinstance(item, dict):
                        continue
                    
                    subject = item.get('subject', '')
                    if not subject or subject in last_subjects:
                        continue
                    
                    last_subjects.add(subject)
                    
                    content = item.get('content', '')
                    code = self.extract_verification_code(content)
                    
                    if code and code not in all_exclude_codes:
                        print(f"  ✅ 找到验证码: {code} (来自: {subject})")
                        self._used_codes.add(code)
                        return code
            
            checked_count += 1
            elapsed = time.time() - start
            if elapsed < 15:
                time.sleep(1)
            elif elapsed < 30:
                time.sleep(2)
            else:
                time.sleep(3)
        
        print("  ⏰ 等待验证码超时")
        return None
    
    def close(self):
        """关闭连接"""
        if self.connection:
            try:
                self.connection.close()
                self.connection.logout()
            except:
                pass


def init_email_client(config):
    """
    初始化邮箱客户端
    
    Args:
        config: 配置字典
        
    Returns:
        EmailClient: 初始化好的客户端实例
    """
    gmail_email = config.get("gmail_email", "")
    gmail_app_password = config.get("gmail_app_password", "")
    email_domain = config.get("email_domain", "")
    proxy = config.get("proxy", "")
    
    if not gmail_email or not gmail_app_password:
        print("❌ 错误: 未配置 Gmail 账号")
        print("   请在 config.json 中设置 gmail_email 和 gmail_app_password")
        sys.exit(1)
    
    if not email_domain:
        print("❌ 错误: 未配置 email_domain")
        print("   请在 config.json 中设置 email_domain")
        sys.exit(1)
    
    client = EmailClient(gmail_email, gmail_app_password, email_domain, proxy=proxy)
    
    print(f"🔑 正在连接 Gmail ({gmail_email})...")
    print(f"📧 邮箱域名: {email_domain}")
    if not client.connect():
        print("❌ Gmail 连接失败，无法继续")
        sys.exit(1)
    
    return client
