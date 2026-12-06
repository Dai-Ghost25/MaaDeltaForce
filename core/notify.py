# core/notify.py
import hmac
import hashlib
import base64
import urllib.parse
import time
import queue
import threading
import logging
import requests

logger = logging.getLogger(__name__)


class DingTalkNotifier:
    """
    钉钉发送器。
    - 未配置 webhook 时自动禁用（enabled=False），所有方法 no-op
    - 异步：send() 只入队，不阻塞任务
    - 限流：默认每次发送间隔 3 秒
    - 兜底：网络异常不会影响任务执行
    """

    def __init__(self, webhook: str = "", secret: str = "", min_interval: float = 3.0):
        self.webhook = (webhook or "").strip()
        self.secret = (secret or "").strip()
        self.min_interval = min_interval
        self.enabled = bool(self.webhook)

        self._pending = 0
        self._pending_lock = threading.Lock()
        self._stop = threading.Event()

        if not self.enabled:
            logger.info("[通知] 未配置 webhook，钉钉推送已禁用")
            self._queue = None
            self._thread = None
            return

        self._queue = queue.Queue()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    # ---------- 内部：签名与发送 ----------

    def _sign(self):
        timestamp = str(round(time.time() * 1000))
        secret_enc = self.secret.encode("utf-8")
        string_to_sign = f"{timestamp}\n{self.secret}"
        hmac_code = hmac.new(secret_enc, string_to_sign.encode("utf-8"),
                             digestmod=hashlib.sha256).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
        return timestamp, sign

    def _send_raw(self, title: str, content: str) -> bool:
        if not self.enabled:
            return False

        url = self.webhook
        if self.secret:
            ts, sign = self._sign()
            url += f"&timestamp={ts}&sign={sign}"

        payload = {
            "msgtype": "markdown",
            "markdown": {"title": title, "text": content},
        }

        try:
            resp = requests.post(url, json=payload, timeout=15)
        except Exception as e:
            logger.error(f"[钉钉] 请求异常: {e}")
            return False

        try:
            data = resp.json()
        except ValueError:
            logger.error(f"[钉钉] 返回非 JSON: {resp.status_code} {resp.text[:200]}")
            return False

        ok = data.get("errcode") == 0
        if ok:
            logger.info(f"[钉钉] 发送成功: {title}")
        else:
            logger.error(f"[钉钉] 返回错误: {data}")
        return ok

    # ---------- 内部：后台消费 ----------

    def _worker(self):
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=1)
            except queue.Empty:
                continue

            if item is None:
                with self._pending_lock:
                    self._pending -= 1
                break

            title, content = item
            try:
                self._send_raw(title, content)
            finally:
                with self._pending_lock:
                    self._pending -= 1

            if not self._stop.is_set():
                time.sleep(self.min_interval)

    # ---------- 对外接口 ----------

    def send(self, title: str, content: str):
        if not self.enabled:
            return
        with self._pending_lock:
            self._pending += 1
        self._queue.put((title, content))

    def send_sync(self, title: str, content: str) -> bool:
        return self._send_raw(title, content)

    def flush(self, timeout: float = 120.0) -> bool:
        if not self.enabled:
            return True

        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._pending_lock:
                if self._pending == 0:
                    return True
            time.sleep(0.2)

        with self._pending_lock:
            logger.warning(f"[钉钉] flush 超时，仍有 {self._pending} 条未发完")
        return False

    def shutdown(self, timeout: float = 120.0):
        if not self.enabled:
            return
        self.flush(timeout=timeout)
        self._stop.set()
        with self._pending_lock:
            self._pending += 1
        self._queue.put(None)
        if self._thread:
            self._thread.join(timeout=10)