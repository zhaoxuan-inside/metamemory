"""Local account authentication. No identity verification, model calls or permanent hidden human key."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass

from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


class AccountError(Exception):
    def __init__(self, code, message, status=400, retry_after=None):
        super().__init__(message)
        self.code, self.message, self.status, self.retry_after = code, message, status, retry_after


def _hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class AccountAuth:
    def __init__(self, db, keys, config):
        self.db, self.keys = db, keys
        values = asdict(config) if is_dataclass(config) else dict(config)
        self.config = values.get("auth", values)
        from ..resources import asset_path

        db.ensure_schema(asset_path("schemas/sqlite_auth_tables.sql"))
        # Random per-database HMAC key for rate identifiers; not an account or credential.
        with db.transaction(lock_key="auth:rate-secret"):
            db.execute(
                "INSERT INTO kv_counters(name,value) VALUES('auth.rate_secret',?) ON CONFLICT(name) DO NOTHING",
                (secrets.token_hex(32),),
            )
            self._rate_secret = bytes.fromhex(
                db.query("SELECT value FROM kv_counters WHERE name='auth.rate_secret'")[0]["value"]
            )

    def _value(self, name, default):
        return self.config.get(name, default)

    def _remote(self, remote):
        if self._value("mode", "local") != "local":
            raise AccountError("AUTH_DISABLED", "本地账号入口未开启", 403)
        try:
            allowed = isinstance(remote, str) and ipaddress.ip_address(remote).is_loopback
        except ValueError:
            allowed = False
        if not allowed:
            raise AccountError("LOCAL_ONLY", "账号入口仅限本机使用", 403)

    def _rate(self, purpose, value, limit):
        now, window = time.time(), self._value("rate_window_seconds", 60)
        bucket = hmac.new(self._rate_secret, (purpose + ":" + value).encode(), hashlib.sha256).hexdigest()
        with self.db.transaction(lock_key="auth-rate:" + bucket):
            rows = self.db.query("SELECT window_start,hits FROM auth_rate_buckets WHERE bucket_key=?", (bucket,))
            if rows and rows[0]["window_start"] + window > now:
                if rows[0]["hits"] >= limit:
                    raise AccountError(
                        "AUTH_RATE_LIMIT",
                        "尝试过于频繁，请稍后重试",
                        429,
                        max(1, int(rows[0]["window_start"] + window - now)),
                    )
                self.db.execute("UPDATE auth_rate_buckets SET hits=hits+1 WHERE bucket_key=?", (bucket,))
            else:
                self.db.execute(
                    "INSERT INTO auth_rate_buckets(bucket_key,window_start,hits) VALUES(?,?,1) "
                    "ON CONFLICT(bucket_key) DO UPDATE SET "
                    "window_start=excluded.window_start,hits=1",
                    (bucket, now),
                )

    def issue_challenge(self, remote):
        self._remote(remote)
        self._rate("challenge", remote, self._value("challenge_limit", 30))
        cookie, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        expiry = time.time() + self._value("challenge_seconds", 300)
        self.db.execute(
            "INSERT INTO auth_challenges(cookie_hash,csrf_hash,remote_hash,expires_at,used) VALUES(?,?,?,?,0)",
            (_hash(cookie), _hash(csrf), _hash(remote), expiry),
        )
        return {"cookie_value": cookie, "csrf_token": csrf, "expires_at": expiry}

    def _consume_challenge(self, cookie, csrf, remote):
        if (
            not isinstance(cookie, str)
            or not isinstance(csrf, str)
            or not 1 <= len(cookie) <= 256
            or not 1 <= len(csrf) <= 256
        ):
            raise AccountError("INVALID_CHALLENGE", "页面验证已失效，请重试", 403)
        with self.db.transaction(lock_key="auth-challenge:" + _hash(cookie)):
            rows = self.db.query("SELECT * FROM auth_challenges WHERE cookie_hash=?", (_hash(cookie),))
            if (
                not rows
                or rows[0]["used"]
                or rows[0]["expires_at"] <= time.time()
                or rows[0]["remote_hash"] != _hash(remote)
                or not hmac.compare_digest(rows[0]["csrf_hash"], _hash(csrf))
            ):
                raise AccountError("INVALID_CHALLENGE", "页面验证已失效，请重试", 403)
            self.db.execute("UPDATE auth_challenges SET used=1 WHERE cookie_hash=?", (_hash(cookie),))

    def _inputs(self, username, password, cookie, csrf, remote):
        self._remote(remote)
        self._rate("remote", remote, self._value("remote_limit", 10))
        self._consume_challenge(cookie, csrf, remote)
        if not isinstance(username, str) or not re.fullmatch(r"[a-zA-Z0-9-]{3,32}", username):
            raise AccountError("INVALID_USERNAME", "用户名需为3–32位字母、数字或短横线")
        canonical = username.lower()
        self._rate("username", canonical, self._value("username_limit", 5))
        self._password(password)
        return canonical

    def _password(self, password):
        # 下限可配置（auth.password_min_length，默认 15）：部署方可按档位放宽；
        # 上限 128 与 1024B 硬顶不变（KDF 输入预算）
        floor = self._value("password_min_length", 15)
        if (
            not isinstance(password, str)
            or not floor <= len(password) <= 128
            or len(password.encode("utf-8")) > 1024
        ):
            raise AccountError("INVALID_PASSWORD", f"密码需为{floor}–128个字符")

    @contextmanager
    def _kdf_lease(self):
        count, ttl = self._value("kdf_parallelism", 2), self._value("kdf_lease_seconds", 60)
        owner, now = secrets.token_hex(24), time.time()
        with self.db.transaction(lock_key="auth:kdf-budget"):
            rows = self.db.query("SELECT * FROM auth_kdf_slots ORDER BY slot_id")
            if not rows:
                for index in range(count):
                    self.db.execute(
                        "INSERT INTO "
                        "auth_kdf_slots(slot_id,lease_owner,expires_at,configured_parallelism,configured_lease_seconds)"
                        " VALUES(?,NULL,NULL,?,?)",
                        (index, count, ttl),
                    )
                rows = self.db.query("SELECT * FROM auth_kdf_slots ORDER BY slot_id")
            if len(rows) != count or any(
                row["configured_parallelism"] != count or row["configured_lease_seconds"] != ttl for row in rows
            ):
                raise AccountError("KDF_CONFIG_CONFLICT", "认证资源配置冲突，请联系维护者", 503)
            free = next((row for row in rows if row["lease_owner"] is None or row["expires_at"] <= now), None)
            if free is None:
                raise AccountError("KDF_BUSY", "登录请求较多，请稍后重试", 429, 1)
            slot = free["slot_id"]
            self.db.execute(
                "UPDATE auth_kdf_slots SET lease_owner=?,expires_at=? WHERE slot_id=?", (owner, now + ttl, slot)
            )
        stop, lost = threading.Event(), threading.Event()

        def heartbeat():
            while not stop.wait(max(1, ttl / 3)):
                try:
                    with self.db.transaction():
                        changed = self.db.execute(
                            "UPDATE auth_kdf_slots SET expires_at=? WHERE slot_id=? AND lease_owner=? AND expires_at>?",
                            (time.time() + ttl, slot, owner, time.time()),
                        ).rowcount
                    if changed != 1:
                        lost.set()
                        return
                except Exception:
                    lost.set()
                    return

        thread = threading.Thread(target=heartbeat, name="auth-kdf-lease", daemon=True)
        thread.start()
        try:
            yield
            rows = self.db.query(
                "SELECT 1 FROM auth_kdf_slots WHERE slot_id=? AND lease_owner=? AND expires_at>?",
                (slot, owner, time.time()),
            )
            if lost.is_set() or not rows:
                raise AccountError("KDF_LEASE_LOST", "本次验证未完成，请重试", 503)
        finally:
            stop.set()
            thread.join(timeout=2)
            self.db.execute(
                "UPDATE auth_kdf_slots SET lease_owner=NULL,expires_at=NULL WHERE slot_id=? AND lease_owner=?",
                (slot, owner),
            )

    def _derive(self, password, salt):
        with self._kdf_lease():
            return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password.encode("utf-8"))

    def _verify_password(self, account, password):
        self._password(password)
        if account is None:
            self._derive(password, secrets.token_bytes(16))
            return False
        if account["password_scheme"] != "scrypt-v1" or json.loads(account["kdf_params"]) != {
            "n": 2**17,
            "r": 8,
            "p": 1,
            "length": 32,
        }:
            raise AccountError("PASSWORD_FORMAT_UNAVAILABLE", "暂时无法验证此账号，请联系维护者", 503)
        actual = self._derive(password, bytes.fromhex(account["password_salt"]))
        return hmac.compare_digest(actual, bytes.fromhex(account["password_hash"]))

    def _new_session(self, account, old_cookie):
        raw = self.keys.create(
            account["tenant_id"],
            account["domain_id"],
            account["owner_actor"],
            role="admin",
            principal_kind="human",
            owner_actor=account["owner_actor"],
            credential_kind="browser",
            entropy_bytes=32,
        )
        credential, csrf, now = _hash(raw), secrets.token_urlsafe(32), time.time()
        absolute = now + self._value("session_absolute_seconds", 43200)
        idle = min(absolute, now + self._value("session_idle_seconds", 1800))
        self.db.execute(
            "INSERT INTO "
            "browser_sessions(credential_id,account_id,csrf_token,created_at,last_seen_at,idle_expires_at,absolute_expires_at,password_version,revoked_at)"
            " VALUES(?,?,?,?,?,?,?,?,NULL)",
            (credential, account["account_id"], csrf, now, now, idle, absolute, account["password_version"]),
        )
        if isinstance(old_cookie, str) and old_cookie:
            self.db.execute(
                "UPDATE browser_sessions SET revoked_at=? WHERE credential_id=? AND revoked_at IS NULL",
                (now, _hash(old_cookie)),
            )
        result = self.session_payload(raw, touch=False)
        if result is None:
            raise AccountError("SESSION_UNAVAILABLE", "未能建立登录会话，请重试", 503)
        result["cookie_value"] = raw
        return result

    def register(self, username, password, challenge_cookie, csrf_token, remote, old_cookie=""):
        canonical = self._inputs(username, password, challenge_cookie, csrf_token, remote)
        salt = secrets.token_bytes(16)
        derived = self._derive(password, salt)
        with self.db.transaction(lock_key="auth-username:" + _hash(canonical)):
            if self.db.query("SELECT 1 FROM accounts WHERE username_canonical=?", (canonical,)):
                raise AccountError("ACCOUNT_UNAVAILABLE", "此用户名暂不可注册，请更换或尝试登录", 409)
            account_id, tenant, domain, actor = (
                prefix + secrets.token_hex(16) for prefix in ("acc_", "t_", "d_", "u_")
            )
            self.db.execute(
                "INSERT INTO "
                "accounts(account_id,username_canonical,username_display,tenant_id,domain_id,owner_actor,password_scheme,password_salt,password_hash,kdf_params,status,password_version,created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,'active',1,?)",
                (
                    account_id,
                    canonical,
                    username,
                    tenant,
                    domain,
                    actor,
                    "scrypt-v1",
                    salt.hex(),
                    derived.hex(),
                    json.dumps({"n": 2**17, "r": 8, "p": 1, "length": 32}),
                    time.time(),
                ),
            )
            account = dict(self.db.query("SELECT * FROM accounts WHERE account_id=?", (account_id,))[0])
            return self._new_session(account, old_cookie)

    def login(self, username, password, challenge_cookie, csrf_token, remote, old_cookie=""):
        canonical = self._inputs(username, password, challenge_cookie, csrf_token, remote)
        rows = self.db.query("SELECT * FROM accounts WHERE username_canonical=?", (canonical,))
        account = dict(rows[0]) if rows else None
        verified = self._verify_password(account, password)
        if not verified or account["status"] != "active":
            raise AccountError("AUTHENTICATION_FAILED", "用户名或密码不正确", 401)
        with self.db.transaction(lock_key="auth-account:" + account["account_id"]):
            current = self.db.query(
                "SELECT * FROM accounts WHERE account_id=? AND status='active' AND password_version=?",
                (account["account_id"], account["password_version"]),
            )
            if not current:
                raise AccountError("AUTHENTICATION_FAILED", "用户名或密码不正确", 401)
            return self._new_session(dict(current[0]), old_cookie)

    def resolve_session(self, cookie_value, touch=True):
        if not isinstance(cookie_value, str) or not 1 <= len(cookie_value) <= 256:
            return None
        credential = _hash(cookie_value)
        with self.db.transaction(lock_key="auth-session:" + credential):
            identity = self.keys.identity_by_id(credential, purpose="browser")
            if identity is None:
                return None
            if touch:
                now = time.time()
                self.db.execute(
                    "UPDATE browser_sessions SET last_seen_at=?,idle_expires_at=CASE WHEN "
                    "absolute_expires_at<? THEN absolute_expires_at ELSE ? END WHERE "
                    "credential_id=?",
                    (
                        now,
                        now + self._value("session_idle_seconds", 1800),
                        now + self._value("session_idle_seconds", 1800),
                        credential,
                    ),
                )
            identity["web_session_id"] = credential
            return identity

    def session_payload(self, cookie_value, touch=True):
        identity = self.resolve_session(cookie_value, touch=touch)
        if identity is None:
            return None
        rows = self.db.query(
            "SELECT s.csrf_token,s.idle_expires_at,s.absolute_expires_at,a.username_display FROM"
            " browser_sessions s JOIN accounts a ON a.account_id=s.account_id WHERE "
            "s.credential_id=?",
            (identity["credential_id"],),
        )
        if not rows:
            return None
        row = rows[0]
        return {
            "identity": identity,
            "user": {"username": row["username_display"]},
            "csrf_token": row["csrf_token"],
            "idle_expires_at": row["idle_expires_at"],
            "absolute_expires_at": row["absolute_expires_at"],
        }

    def check_csrf(self, identity, csrf_token):
        if not isinstance(csrf_token, str) or len(csrf_token) > 256:
            return False
        credential = identity.get("credential_id", "")
        if self.keys.identity_by_id(credential, purpose="browser") is None:
            return False
        rows = self.db.query("SELECT csrf_token FROM browser_sessions WHERE credential_id=?", (credential,))
        return bool(rows and hmac.compare_digest(rows[0]["csrf_token"], csrf_token))

    def logout(self, cookie_value, csrf_token, all_sessions=False):
        identity = self.resolve_session(cookie_value, touch=False)
        if identity is None:
            return {"logged_out": True, "sessions_revoked": 0}
        if not self.check_csrf(identity, csrf_token):
            raise AccountError("CSRF_REJECTED", "登录验证已失效，请刷新页面后重试", 403)
        if type(all_sessions) is not bool:
            raise AccountError("INVALID_REQUEST", "会话操作无效")
        with self.db.transaction(lock_key="auth-account:" + identity["account_id"]):
            if all_sessions:
                count = self.db.execute(
                    "UPDATE browser_sessions SET revoked_at=? WHERE account_id=? AND revoked_at IS NULL",
                    (time.time(), identity["account_id"]),
                ).rowcount
            else:
                count = self.db.execute(
                    "UPDATE browser_sessions SET revoked_at=? WHERE credential_id=? AND revoked_at IS NULL",
                    (time.time(), identity["credential_id"]),
                ).rowcount
        return {"logged_out": True, "sessions_revoked": count}

    def change_password(self, cookie_value, csrf_token, current_password, new_password, revoke_agents):
        identity = self.resolve_session(cookie_value, touch=False)
        if identity is None or not self.check_csrf(identity, csrf_token):
            raise AccountError("CSRF_REJECTED", "登录验证已失效，请刷新页面后重试", 403)
        if type(revoke_agents) is not bool:
            raise AccountError("INVALID_REQUEST", "请明确选择是否撤销 Agent 凭证")
        self._password(new_password)
        self._rate("password-change", identity["account_id"], self._value("username_limit", 5))
        account = dict(self.db.query("SELECT * FROM accounts WHERE account_id=?", (identity["account_id"],))[0])
        if not self._verify_password(account, current_password):
            raise AccountError("AUTHENTICATION_FAILED", "当前密码不正确", 401)
        salt = secrets.token_bytes(16)
        derived = self._derive(new_password, salt)
        with self.db.transaction(lock_key="auth-account:" + identity["account_id"]):
            if self.keys.identity_by_id(identity["credential_id"], purpose="browser") is None:
                raise AccountError("SESSION_EXPIRED", "登录已失效，请重新登录", 401)
            changed = self.db.execute(
                "UPDATE accounts SET "
                "password_salt=?,password_hash=?,password_version=password_version+1 WHERE "
                "account_id=? AND password_version=? AND status='active'",
                (salt.hex(), derived.hex(), identity["account_id"], account["password_version"]),
            ).rowcount
            if changed != 1:
                raise AccountError("ACCOUNT_CHANGED", "账号状态已变化，请重新登录", 409)
            self.db.execute(
                "UPDATE browser_sessions SET revoked_at=? WHERE account_id=? AND revoked_at IS NULL",
                (time.time(), identity["account_id"]),
            )
            count = 0
            if revoke_agents:
                count = self.db.execute(
                    "DELETE FROM api_keys WHERE tenant_id=? AND domain_id=? AND role='agent' AND"
                    " EXISTS (SELECT 1 FROM credential_owners c WHERE "
                    "c.credential_id=api_keys.key_hash AND c.owner_actor=?) AND NOT EXISTS "
                    "(SELECT 1 FROM credential_types kind WHERE "
                    "kind.credential_id=api_keys.key_hash AND kind.kind!='api')",
                    (identity["tenant_id"], identity["domain_id"], identity["owner_actor"]),
                ).rowcount
        return {"changed": True, "requires_login": True, "agents_revoked": count}
