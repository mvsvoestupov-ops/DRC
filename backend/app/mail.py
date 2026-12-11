"""Отправка писем через корпоративный SMTP (АО НК / mail.ao-nk.site)."""
from __future__ import annotations

import hashlib
import html
import os
import secrets
import smtplib
import socket
import ssl
import time
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

CONFIRM_TTL_DAYS = 14
RESET_TTL_HOURS = 2
REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]

# Как у ps/id: smtp.lite-host.in (не Яндекс). Пароль только из .env.
_DEFAULT_SMTP_HOST = "smtp.lite-host.in"
_DEFAULT_SMTP_PORT = "465"
_DEFAULT_SMTP_FROM = "system@id.ao-nk.ru"


def _load_env_file(path: Path, *, override_empty: bool = True) -> None:
    if not path.is_file():
        return
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().lstrip("\ufeff")
        value = value.strip().strip('"').strip("'")
        if not key:
            continue
        current = os.environ.get(key)
        if current is None or (override_empty and not str(current).strip()):
            os.environ[key] = value


_load_env_file(BACKEND_DIR / ".env")
_load_env_file(REPO_ROOT / ".env")


def _read_password_file() -> tuple[str, str]:
    path = REPO_ROOT / "PassForDRC_mail.txt"
    if not path.is_file():
        return "", ""
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError:
        return "", ""
    if not lines:
        return "", ""
    if len(lines) == 1:
        return "", lines[0]
    if "@" in lines[0]:
        return lines[0], lines[1]
    return "", lines[0]


def _env_flag(name: str, default: bool = False) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def smtp_settings() -> dict:
    file_user, file_password = _read_password_file()
    host = (os.getenv("SMTP_HOST") or _DEFAULT_SMTP_HOST).strip()
    port = int(os.getenv("SMTP_PORT") or _DEFAULT_SMTP_PORT)
    user = (os.getenv("SMTP_USER") or file_user or "").strip()
    password = (os.getenv("SMTP_PASSWORD") or file_password).strip()
    sender = (os.getenv("SMTP_FROM") or user or _DEFAULT_SMTP_FROM).strip()
    # 465 = implicit SSL; 587 = STARTTLS; 25 = часто без TLS во внутренней сети
    use_ssl = port == 465 or _env_flag("SMTP_SSL", False)
    use_tls = (not use_ssl) and _env_flag("SMTP_TLS", port == 587)
    # Внутренний postfix (mynetworks) часто без логина
    use_auth = _env_flag("SMTP_AUTH", bool(user and password))
    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "sender": sender,
        "from_name": os.getenv("SMTP_FROM_NAME") or "Цифровой реестр компетенций",
        "use_ssl": use_ssl,
        "use_tls": use_tls,
        "use_auth": use_auth,
        "tls_verify": _env_flag("SMTP_TLS_VERIFY", True),
    }


def fallback_smtp_settings(primary: dict) -> dict | None:
    """Внутренний postfix, если внешний SMTP отверг получателя.

    smtp.lite-host.in на часть внешних адресов (в том числе *.gov.ru)
    отвечает 535 5.7.0 Unknown recipient уже на RCPT TO и письмо не ставит
    в очередь. mail.ao-nk.site принимает конверт и доставляет сам.
    """
    if not _env_flag("SMTP_FALLBACK", True):
        return None
    host = (os.getenv("SMTP_FALLBACK_HOST") or "mail.ao-nk.site").strip()
    port = int(os.getenv("SMTP_FALLBACK_PORT") or "25")
    if host == primary["host"] and port == int(primary["port"]):
        return None
    use_ssl = port == 465 or _env_flag("SMTP_FALLBACK_SSL", False)
    use_auth = _env_flag("SMTP_FALLBACK_AUTH", False)
    return {
        "host": host,
        "port": port,
        "user": (os.getenv("SMTP_FALLBACK_USER") or "").strip(),
        "password": (os.getenv("SMTP_FALLBACK_PASSWORD") or "").strip(),
        "sender": primary["sender"],
        "from_name": primary["from_name"],
        "use_ssl": use_ssl,
        "use_tls": (not use_ssl) and _env_flag("SMTP_FALLBACK_TLS", False),
        "use_auth": use_auth,
        "tls_verify": primary["tls_verify"],
        "force_ipv4": False,
    }


def frontend_base_url(request=None) -> str:
    configured = (os.getenv("PUBLIC_APP_URL") or os.getenv("FRONTEND_URL") or "").strip().rstrip("/")
    if configured:
        return configured
    if request is not None:
        origin = (request.headers.get("origin") or "").strip().rstrip("/")
        if origin:
            return origin
        referer = (request.headers.get("referer") or "").strip()
        if referer:
            from urllib.parse import urlparse

            parsed = urlparse(referer)
            if parsed.scheme and parsed.netloc:
                return f"{parsed.scheme}://{parsed.netloc}"
    return "https://drc.ao-nk.ru"


def hash_confirm_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_confirm_token(user) -> str:
    raw = secrets.token_urlsafe(32)
    user.email_confirmed = False
    user.email_confirm_token = hash_confirm_token(raw)
    user.email_confirm_expires = datetime.utcnow() + timedelta(days=CONFIRM_TTL_DAYS)
    return raw


def confirmation_link(base_url: str, token: str) -> str:
    return f"{base_url.rstrip('/')}/confirm-email?token={token}"


def issue_reset_token(user) -> str:
    raw = secrets.token_urlsafe(32)
    user.password_reset_token = hash_confirm_token(raw)
    user.password_reset_expires = datetime.utcnow() + timedelta(hours=RESET_TTL_HOURS)
    return raw


def reset_password_link(base_url: str, token: str) -> str:
    return f"{base_url.rstrip('/')}/reset-password?token={token}"


def _invite_bodies(login: str, password: str | None, confirm_url: str) -> tuple[str, str]:
    safe_login = html.escape(login)
    safe_url = html.escape(confirm_url)
    if password:
        safe_password = html.escape(password)
        creds_text = f"Логин (email): {login}\nПароль: {password}\n\n"
        creds_html = (
            f"<p><strong>Логин (email):</strong> {safe_login}<br/>"
            f"<strong>Пароль:</strong> {safe_password}</p>"
        )
        after_text = "После подтверждения войдите на сайт с указанными логином и паролем.\n"
        after_html = "После подтверждения войдите на сайт с указанными логином и паролем."
    else:
        creds_text = f"Логин (email): {login}\nПароль — тот, который был указан в первом письме.\n\n"
        creds_html = (
            f"<p><strong>Логин (email):</strong> {safe_login}<br/>"
            "Пароль — тот, который был указан в первом письме.</p>"
        )
        after_text = "После подтверждения войдите на сайт со своим паролем.\n"
        after_html = "После подтверждения войдите на сайт со своим паролем."
    text = (
        "Здравствуйте!\n\n"
        "Для вас создана учётная запись в Цифровом реестре компетенций.\n\n"
        f"{creds_text}"
        "Чтобы активировать доступ, перейдите по ссылке подтверждения:\n"
        f"{confirm_url}\n\n"
        f"Ссылка действует 14 дней. {after_text}"
        "Если вы не ожидали это письмо, просто проигнорируйте его.\n"
    )
    html_body = f"""\
<html>
  <body style="font-family: Arial, sans-serif; color: #212529; line-height: 1.5;">
    <p>Здравствуйте!</p>
    <p>Для вас создана учётная запись в <strong>Цифровом реестре компетенций</strong>.</p>
    {creds_html}
    <p>
      <a href="{safe_url}" style="display:inline-block;background:#215e71;color:#fff;padding:10px 16px;text-decoration:none;border-radius:6px;">
        Подтвердить email и активировать доступ
      </a>
    </p>
    <p style="font-size:13px;color:#5c656c;">
      Если кнопка не открывается, скопируйте ссылку в браузер:<br/>
      {safe_url}
    </p>
    <p style="font-size:13px;color:#5c656c;">
      Ссылка действует 14 дней. {after_html}
    </p>
  </body>
</html>
"""
    return text, html_body


def _ipv4_socket(host: str, port: int, timeout: float):
    last_error: OSError | None = None
    for family, socktype, proto, _, sockaddr in socket.getaddrinfo(
        host, port, socket.AF_INET, socket.SOCK_STREAM
    ):
        sock = socket.socket(family, socktype, proto)
        try:
            sock.settimeout(timeout)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_error = exc
            sock.close()
    if last_error:
        raise last_error
    raise OSError(f"Нет IPv4-адреса для {host}")


class _SMTP_SSL(smtplib.SMTP_SSL):
    def _get_socket(self, host, port, timeout):
        sock = _ipv4_socket(host, port, timeout)
        return self.context.wrap_socket(sock, server_hostname=self._host or host)


class _SMTP(smtplib.SMTP):
    def _get_socket(self, host, port, timeout):
        return _ipv4_socket(host, port, timeout)


def _smtp_context(settings: dict) -> ssl.SSLContext:
    context = ssl.create_default_context()
    if not settings["tls_verify"]:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def _deliver_via(settings: dict, message: EmailMessage, to_addr: str) -> None:
    if settings["use_auth"]:
        if not settings["user"]:
            raise RuntimeError("Не задан ящик SMTP_USER (нужен при SMTP_AUTH=1)")
        if not settings["password"]:
            raise RuntimeError("Не задан пароль SMTP_PASSWORD или PassForDRC_mail.txt")

    host = settings["host"]
    port = int(settings["port"])
    timeout = float(os.getenv("SMTP_TIMEOUT") or "15")
    helo = (os.getenv("SMTP_HELO") or "drc.ao-nk.ru").strip()
    context = _smtp_context(settings)
    started = time.monotonic()
    force_ipv4 = bool(settings.get("force_ipv4"))
    try:
        if settings["use_ssl"]:
            client_cls = _SMTP_SSL if force_ipv4 else smtplib.SMTP_SSL
            with client_cls(host, port, local_hostname=helo, timeout=timeout, context=context) as server:
                if settings["use_auth"]:
                    server.login(settings["user"], settings["password"])
                server.send_message(message, from_addr=settings["sender"], to_addrs=[to_addr])
        else:
            client_cls = _SMTP if force_ipv4 else smtplib.SMTP
            with client_cls(host, port, local_hostname=helo, timeout=timeout) as server:
                if settings["use_tls"]:
                    server.starttls(context=context)
                if settings["use_auth"]:
                    server.login(settings["user"], settings["password"])
                server.send_message(message, from_addr=settings["sender"], to_addrs=[to_addr])
    except smtplib.SMTPAuthenticationError as exc:
        raise RuntimeError(
            "SMTP отклонил вход. Проверьте SMTP_USER/SMTP_PASSWORD "
            "или отправку без auth (SMTP_AUTH=0) во внутренней сети."
        ) from exc
    print(
        f"SMTP sent to {to_addr} via {host}:{port} "
        f"auth={int(settings['use_auth'])} in {time.monotonic() - started:.1f}s"
    )


def send_email(to_addr: str, subject: str, text_body: str, html_body: str | None = None) -> None:
    settings = smtp_settings()
    settings["force_ipv4"] = True
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f'{settings["from_name"]} <{settings["sender"]}>'
    message["To"] = to_addr
    message.set_content(text_body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    try:
        _deliver_via(settings, message, to_addr)
        return
    except Exception as primary_exc:
        primary_error = f"{settings['host']}:{settings['port']}: {primary_exc}"
        fallback = fallback_smtp_settings(settings)
        if fallback is None:
            raise RuntimeError(f"Не удалось отправить письмо через {primary_error}") from primary_exc
        print(f"SMTP primary failed for {to_addr}: {primary_error}; retry {fallback['host']}:{fallback['port']}")
        try:
            _deliver_via(fallback, message, to_addr)
        except Exception as fallback_exc:
            raise RuntimeError(
                "Не удалось отправить письмо через "
                f"{primary_error} | {fallback['host']}:{fallback['port']}: {fallback_exc}"
            ) from fallback_exc


def send_collaboration_invite_email(
    to_addr: str,
    leader_name: str,
    competence_name: str,
    projects_url: str,
) -> None:
    safe_url = html.escape(projects_url)
    safe_leader = html.escape(leader_name or "Руководитель рабочей группы")
    safe_name = html.escape(competence_name or "компетенции")
    text = (
        "Здравствуйте!\n\n"
        f"{leader_name or 'Руководитель рабочей группы'} добавил вас в рабочую группу "
        f"по разработке компетенции «{competence_name}».\n\n"
        "Войдите в реестр и откройте раздел «Мои проекты», чтобы совместно править черновик на всех шагах:\n"
        f"{projects_url}\n"
    )
    html_body = f"""\
<html>
  <body style="font-family: Arial, sans-serif; color: #212529; line-height: 1.5;">
    <p>Здравствуйте!</p>
    <p>
      <strong>{safe_leader}</strong> добавил вас в рабочую группу по разработке компетенции
      «<strong>{safe_name}</strong>». Вы можете совместно править черновик на всех шагах.
    </p>
    <p>
      <a href="{safe_url}" style="display:inline-block;background:#1E40AF;color:#fff;padding:10px 16px;text-decoration:none;border-radius:6px;">
        Открыть мои проекты
      </a>
    </p>
    <p style="font-size:13px;color:#5c656c;">
      Если кнопка не открывается, скопируйте ссылку в браузер:<br/>
      {safe_url}
    </p>
  </body>
</html>
"""
    send_email(to_addr, "Приглашение в рабочую группу компетенции", text, html_body)


def send_invite_email(to_addr: str, password: str | None, confirm_url: str) -> None:
    text_body, html_body = _invite_bodies(to_addr, password, confirm_url)
    send_email(
        to_addr,
        "Доступ к Цифровому реестру компетенций",
        text_body,
        html_body,
    )


def send_reset_password_email(to_addr: str, reset_url: str) -> None:
    safe_url = html.escape(reset_url)
    text = (
        "Здравствуйте!\n\n"
        "Мы получили запрос на восстановление пароля в Цифровом реестре компетенций.\n\n"
        "Чтобы задать новый пароль, перейдите по ссылке:\n"
        f"{reset_url}\n\n"
        "Ссылка действует 2 часа. Если вы не запрашивали сброс пароля, проигнорируйте это письмо.\n"
    )
    html_body = f"""\
<html>
  <body style="font-family: Arial, sans-serif; color: #212529; line-height: 1.5;">
    <p>Здравствуйте!</p>
    <p>Мы получили запрос на восстановление пароля в <strong>Цифровом реестре компетенций</strong>.</p>
    <p>
      <a href="{safe_url}" style="display:inline-block;background:#215e71;color:#fff;padding:10px 16px;text-decoration:none;border-radius:6px;">
        Задать новый пароль
      </a>
    </p>
    <p style="font-size:13px;color:#5c656c;">
      Если кнопка не открывается, скопируйте ссылку в браузер:<br/>
      {safe_url}
    </p>
    <p style="font-size:13px;color:#5c656c;">Ссылка действует 2 часа. Если вы не запрашивали сброс, просто проигнорируйте письмо.</p>
  </body>
</html>
"""
    send_email(to_addr, "Восстановление пароля", text, html_body)
