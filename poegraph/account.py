"""Public OAuth client for this local app. No client secrets or persistent tokens."""
import base64
import hashlib
from http.client import HTTPSConnection, HTTPException
from http.cookies import SimpleCookie, CookieError
import json
import math
import os
import re
import secrets
from threading import RLock
import time
from urllib.parse import quote, urlencode

SCOPE = "account:characters"
AUTH = "www.pathofexile.com"
API = "api.pathofexile.com"


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def delay(headers):
    """Stop requests when a policy window fills. Treat all policies conservatively."""
    seconds = 0
    retry = headers.get("Retry-After", "")
    if retry:
        seconds = int(retry) if retry.isdecimal() else 60
    for raw in headers.get("X-Rate-Limit-Rules", "").split(","):
        if not raw.strip():
            continue
        key = "X-Rate-Limit-" + raw.strip().title()
        for rule, state in zip(headers.get(key, "").split(","), headers.get(key+"-State","").split(",")):
            try:
                limit, window, _ = map(int, rule.strip().split(":"))
                hits, period, wait = map(int, state.strip().split(":"))
            except ValueError:
                continue
            seconds = max(seconds, wait, max(window, period) if hits >= limit else 0)
    return seconds


class Account:
    """One authenticated browser on the local server. Bind both PKCE legs to it."""
    def __init__(self, port, client=None, contact=None):
        self.client = client if client is not None else os.environ.get("ATLAS_GGG_CLIENT_ID", "")
        self.contact = contact if contact is not None else os.environ.get("ATLAS_GGG_CONTACT", "")
        self.enabled = bool(re.fullmatch(r"[a-zA-Z0-9._-]{1,120}",self.client)
                            and re.fullmatch(r"[!-~]{3,180}", self.contact))
        self.redirect = f"http://127.0.0.1:{port}/oauth/callback"
        self.cookie = f"atlas-auth-{port}"
        self.lock = RLock()
        self.blocked = 0
        self.clear()

    def clear(self):
        self.owner = self.verifier = self.state = self.access = self.refresh = None
        self.until = self.expires = 0
        self.roster = {}
        self.last = None

    def owns(self, header):
        try:
            jar = SimpleCookie(header or "")
            return bool(self.owner and self.cookie in jar and
                        secrets.compare_digest(jar[self.cookie].value, self.owner))
        except (CookieError, TypeError):
            return False

    def login(self, header):
        with self.lock:
            if not self.enabled:
                raise ValueError("Для входа нужен зарегистрированный клиент Build Atlas.")
            if self.access and not self.owns(header) and self.expires > time.monotonic():
                raise ValueError("Аккаунт уже подключён в другом браузере. Сначала отключи его там.")
            self.clear()
            self.owner = secrets.token_urlsafe(32)
            self.state = secrets.token_urlsafe(32)
            self.verifier = secrets.token_urlsafe(48)
            self.until = time.monotonic()+300
            challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).rstrip(b"=")
            url = f"https://{AUTH}/oauth/authorize?"+urlencode(dict(client_id=self.client, response_type="code",
                 scope=SCOPE, redirect_uri=self.redirect, state=self.state,
                 code_challenge=challenge, code_challenge_method="S256"))
            return url, f"{self.cookie}={self.owner}; Path=/; HttpOnly; SameSite=Lax"

    def _request(self, host, path, form=None):
        if self.blocked > time.monotonic():
            raise ValueError(f"GGG ограничила запросы. Подожди {math.ceil(self.blocked-time.monotonic())} с.")
        headers = {"User-Agent": f"OAuth {self.client}/1.0.0 (contact: {self.contact}) BuildAtlas",
                   "Accept":"application/json"}
        if form is None:
            headers["Authorization"] = "Bearer " + self.access
        else:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        conn = HTTPSConnection(host, timeout=15)
        try:
            conn.request("GET" if form is None else "POST", path,
                         urlencode(form) if form is not None else None, headers)
            reply = conn.getresponse()
            wait = delay(reply.headers)
            if reply.status == 429:
                wait = wait or 60
            if wait:
                self.blocked = time.monotonic()+wait+1
            if reply.status == 429:
                raise ValueError(f"Лимит GGG. Повтори через {wait+1} с.")
            if reply.status in (401,403) or (form is not None and reply.status == 400):
                self.clear()
                raise ValueError("GGG отклонила авторизацию. Войди снова.")
            if reply.status != 200:
                raise ValueError(f"GGG не вернула данные (HTTP {reply.status}).")
            raw = reply.read(4*1024*1024+1)
            if len(raw)>4*1024*1024:
                raise ValueError("Слишком большой ответ GGG.")
            result = json.loads(raw)
            if not isinstance(result,dict):
                raise ValueError("Неизвестный формат ответа GGG.")
            return result
        except (HTTPException,OSError,UnicodeError,json.JSONDecodeError,RecursionError):
            raise ValueError("Не удалось прочитать ответ GGG. Проверь подключение.") from None
        finally:
            conn.close()

    def _token(self, **kw):
        data = self._request(AUTH, "/oauth/token", dict(client_id=self.client, **kw))
        access, life = data.get("access_token"), data.get("expires_in")
        if (not isinstance(access,str) or not access or type(life) is not int or life < 1
                or SCOPE not in str(data.get("scope", SCOPE)).split()
                or str(data.get("token_type","")).lower() != "bearer"):
            self.clear()
            raise ValueError("GGG не предоставила доступ к персонажам.")
        self.access, self.expires = access, time.monotonic()+life
        self.refresh = data.get("refresh_token", self.refresh)

    def complete(self, header, state, code):
        with self.lock:
            if (not self.owns(header) or not self.state or time.monotonic() > self.until
                or not state.isascii() or not secrets.compare_digest(self.state,state)):
                raise ValueError("Запрос входа устарел или открыт в другом браузере.")
            verifier, self.verifier, self.state = self.verifier, None, None
            if not code or len(code)>2048:
                raise ValueError("Вход отменён.")
            self._token(grant_type="authorization_code",code=code,redirect_uri=self.redirect,
                        code_verifier=verifier,scope=SCOPE)

    def action(self, header, data):
        with self.lock:
            op = data.get("action")
            connected = bool(self.owns(header) and self.access)
            if op == "status":
                return dict(available=self.enabled, connected=connected)
            if not connected:
                raise ValueError("Сначала авторизуйся в Path of Exile.")
            if op == "disconnect":
                self.clear()
                return {"connected":False}
            if op not in ("list","pull"):
                raise ValueError("Неизвестный запрос аккаунта.")
            if time.monotonic()+45 >= self.expires:
                if not self.refresh:
                    self.clear()
                    raise ValueError("Сессия истекла. Войди снова.")
                self._token(grant_type="refresh_token",refresh_token=self.refresh)
            if op=="list":
                rows = self._request(API, "/character/poe2").get("characters")
                if not isinstance(rows,list):
                    raise ValueError("Нет списка персонажей в ответе GGG.")
                self.roster = {r["name"]:{k:r.get(k) for k in ("name","class","level","league")}
                               for r in rows if isinstance(r,dict) and isinstance(r.get("name"),str)}
                return {"characters":list(self.roster.values())}
            name = data.get("name")
            if not isinstance(name,str) or name not in self.roster:
                raise ValueError("Выбери персонажа из своего аккаунта.")
            if self.last and self.last[0]==name and self.last[1]>time.monotonic():
                character = self.last[2]
            else:
                character = self._request(API, "/character/poe2/"+quote(name,safe="")).get("character")
                if not isinstance(character,dict) or character.get("name") != name:
                    raise ValueError("GGG не вернула выбранного персонажа.")
                # Inventory unrelated to the build should neither be retained nor trigger an update.
                character.pop("inventory",None)
                self.last = name,time.monotonic()+60,character
            stamp = digest(character)
            if data.get("previous")==stamp:
                return {"digest":stamp,"build":""}
            return {"digest":stamp,"character":character}
