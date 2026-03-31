"""
Gmail 邮箱客户端模块
使用 IMAP 协议接收验证邮件
"""

import sys
import time
import random
import string
import re
import imaplib


class GmailClient:
    """Gmail 邮箱服务客户端"""
    
    def __init__(self, email, app_password, proxy=None):
        """
        初始化 Gmail 客户端
        
        Args:
            email: Gmail 地址
            app_password: Gmail App Password
            proxy: 代理地址（可选）
        """
        self.email = email
        self.app_password = app_password
        self.proxy = proxy
        self.connection = None
        self.selected_mailbox = None
    
    def connect(self):
        """连接到 Gmail IMAP"""
        try:
            if self.proxy:
                import socket
                socket.setdefaulttimeout(30)
            
            self.connection = imaplib.IMAP4_SSL('imap.gmail.com', 993)
            self.connection.login(self.email, self.app_password)
            print(f"✅ Gmail 连接成功: {self.email}")
            return True
        except Exception as e:
            print(f"❌ Gmail 连接失败: {e}")
            return False
    
    def create_temp_email(self):
        """
        创建临时邮箱地址（实际上是使用主邮箱）
        
        Returns:
            tuple: (email, email) - 邮箱地址
        """
        return self.email, self.email
    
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
            for email_id in email_ids[-10:]:
                status, msg_data = self.connection.fetch(email_id, '(RFC822)')
                if status == 'OK':
                    from email import message_from_bytes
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
        
        patterns = [
            r"Verification code:?\s*(\d{6})",
            r"code is\s*(\d{6})",
            r"代码为[:：]?\s*(\d{6})",
            r"验证码[:：]?\s*(\d{6})",
            r">\s*(\d{6})\s*<",
            r"(?<![#&])\b(\d{6})\b",
            r"(\d{6})",
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, content, re.IGNORECASE)
            for code in matches:
                if code in ["000000", "111111", "123456", "177010"]:
                    continue
                return code
        return None
    
    def wait_for_verification_code(self, email, timeout=60, exclude_codes=None):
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
        ]
        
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
            
            elapsed = time.time() - start
            if elapsed < 15:
                time.sleep(1)
            else:
                time.sleep(2)
        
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


def init_gmail_client(config):
    """
    初始化 Gmail 客户端
    
    Args:
        config: 配置字典
        
    Returns:
        GmailClient: 初始化好的客户端实例
    """
    email = config.get("gmail_email", "")
    app_password = config.get("gmail_app_password", "")
    proxy = config.get("proxy", "")
    
    if not email or not app_password:
        print("❌ 错误: 未配置 Gmail 账号")
        print("   请在 config.json 中设置 gmail_email 和 gmail_app_password")
        sys.exit(1)
    
    client = GmailClient(email, app_password, proxy=proxy)
    
    print(f"🔑 正在连接 Gmail ({email})...")
    if not client.connect():
        print("❌ Gmail 连接失败，无法继续")
        sys.exit(1)
    
    return client
