#!/usr/bin/env python3
"""Однократная настройка TCP/8443 администратором AnixiHost 4.2."""
import argparse
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlencode

HOSTCTL = Path("/usr/local/libexec/anixihost/hostctl")
LIB = HOSTCTL.parent / "lib" / "deploy.sh"
REG = Path("/etc/anixihost-agent/projects")
WORK = Path("/srv/anixihost/projects")
LOCK = Path("/run/lock/anixihost")
GRANT = "anixitg-8443.json"
ORIGINAL = "7bd83504b2de03da8d7b239dc0ce5c8c4f6e6bf605c92c352db0becadebee2ab"
ANCHOR = '    chmod 600 "$next"\n'
# После штатной политики и преобразования, перед проверкой итогового Compose.
# Данные репозитория не могут указать произвольный порт или дать разрешение.
HOOK = r'''    # AnixiTG: публикация только с допуском в реестре root
    if [[ -f $AH_REG/$id/anixitg-8443.json ]]; then
        local tg_model
        tg_model=$(mktemp "$w/.anixitg.XXXXXXXX") || return 1
        if ! jq -e --slurpfile grant "$AH_REG/$id/anixitg-8443.json" \
            --slurpfile project "$AH_REG/$id/project.json" '
            if ($project[0] | {id,repo,branch,created_at}) != $grant[0] or
               .services.mtproxy.build == null or
               (.services.mtproxy.ports | length) != 1 or
               .services.mtproxy.ports[0].target != 8080 or
               .services.mtproxy.ports[0].host_ip != "127.0.0.1"
            then error("AnixiTG: проверьте разрешение и маршрут mtproxy:8080")
            else .services.mtproxy.ports += [{mode:"ingress",host_ip:"0.0.0.0",target:8443,published:"8443",protocol:"tcp"}]
            end' "$next" >"$tg_model" || ! mv -f -- "$tg_model" "$next"; then
            rm -f -- "$tg_model"
            dfail "AnixiTG: не удалось настроить TCP/8443"
            return 1
        fi
        dlog "AnixiTG: разрешён TCP/8443 для mtproxy"
    fi
'''


def atomic(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(data)
    try:
        if path == LIB:
            subprocess.run(["bash", "-n", str(tmp)], check=True)
        tmp.chmod(mode)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def original_and_patched(current):
    original = current.replace(HOOK.encode(), b"", 1)
    if hashlib.sha256(original).hexdigest() != ORIGINAL or original.count(ANCHOR.encode()) != 1:
        raise SystemExit("Версия deploy.sh отличается от server-setup 4.2. Файл не изменён.")
    patched = original.replace(ANCHOR.encode(), (ANCHOR + HOOK).encode())
    if current not in (original, patched):
        raise SystemExit("Нестандартное расположение блока AnixiTG.")
    return original, patched


def install_hook():
    current = LIB.read_bytes()
    original, patched = original_and_patched(current)
    if current == patched:
        return
    mode = stat.S_IMODE(LIB.stat().st_mode)
    atomic(LIB.with_suffix(".sh.pre-anixitg"), original, mode)
    atomic(LIB, patched, mode)


def load(path):
    if not path.is_file() or path.is_symlink():
        raise SystemExit(f"Ожидался файл {path}. Сначала разверните проект в панели.")
    return json.loads(path.read_text())


def grant_data(project):
    return {key: project[key] for key in ("id", "repo", "branch", "created_at")}


def make_links(host, key):
    try:
        addr = ipaddress.IPv4Address(host)
        if not addr.is_global or addr.is_multicast:
            raise ValueError
    except ValueError:
        label = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
        if len(host) > 253 or not re.fullmatch(rf"(?:{label}\.)+[A-Za-z]{{2,63}}", host):
            raise SystemExit("Укажите публичный IPv4 или прямой DNS-адрес после --host.")
    if not re.fullmatch(r"(?:[a-fA-F0-9]{32}){1,2}", key):
        raise SystemExit("Проверьте APP_SECRET в переменных проекта.")
    query = urlencode({"server": host, "port": "8443", "secret": "dd" + key[:32].lower()})
    return f"https://t.me/proxy?{query}\ntg://proxy?{query}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["enable", "disable", "link"])
    parser.add_argument("project", help="Идентификатор проекта в панели")
    parser.add_argument("--host", help="Внешний IPv4 или домен DNS only")
    args = parser.parse_args()
    slug = args.project
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}[a-z0-9]", slug):
        parser.error("Нужен идентификатор проекта, например anixitg.")
    if os.geteuid() != 0:
        raise SystemExit("Запустите от администратора сервера через sudo.")
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME="/root", LC_ALL="C.UTF-8")
    directory = REG / slug
    grant = directory / GRANT
    effective = WORK / slug / "compose.effective.json"
    LOCK.mkdir(mode=0o700, exist_ok=True)
    with (LOCK / "anixitg.lock").open("a") as admin_lock:
        fcntl.flock(admin_lock, fcntl.LOCK_EX)
        with (LOCK / f"project-{slug}.lock").open("a") as project_lock:
            fcntl.flock(project_lock, fcntl.LOCK_EX)
            project = load(directory / "project.json")
            if project["id"] != slug:
                raise SystemExit("Идентификатор не совпадает с реестром.")
            if args.command == "enable":
                model = load(effective)
                service = model["services"].get("mtproxy", {})
                if not service.get("build") or service.get("labels", {}).get("anixihost.project") != slug:
                    raise SystemExit("Сначала разверните AnixiTG как Compose с сервисом mtproxy.")
                if not any(r.get("service") == "mtproxy" and r.get("port") == 8080 and r.get("path") == "/"
                           for r in project["routes"]):
                    raise SystemExit("Нужен маршрут / на mtproxy:8080.")
                other = [p.parent.name for p in REG.glob("*/" + GRANT) if p != grant]
                if other:
                    raise SystemExit("TCP/8443 уже выделен проекту " + other[0])
                install_hook()
                atomic(grant, json.dumps(grant_data(project)).encode())
            elif args.command == "disable":
                if not grant.exists() and not any(
                        str(port.get("published")) == "8443" for port in
                        load(effective)["services"].get("mtproxy", {}).get("ports", [])):
                    print("TCP/8443 для этого проекта уже отключён.")
                    return
                grant.unlink(missing_ok=True)
        if args.command != "link":
            # Штатный deploy сам захватывает project-lock, проверяет HTTP и делает откат.
            result = subprocess.run([HOSTCTL, "project", "deploy", slug])
            if result.returncode:
                raise SystemExit("Деплой не завершён. Проверьте журнал и фактическую публикацию порта в Docker.")
        service = load(effective)["services"].get("mtproxy", {})
        published = any(port.get("host_ip") == "0.0.0.0" and str(port.get("published")) == "8443"
                        and port.get("target") == 8443 for port in service.get("ports", []))
        if args.command == "disable":
            if published:
                raise SystemExit("Публикация порта сохранилась. Остановите проект и проверьте Docker.")
            print("Разрешение отозвано, TCP/8443 убран из конфигурации проекта.")
            return
        if not published:
            raise SystemExit("Нет публикации TCP/8443. Выполните enable.")
        if not sys.stdout.isatty():
            print("Для вывода персональной ссылки запустите link в интерактивном терминале.")
            return
        host = args.host
        if not host:
            info = json.loads(subprocess.check_output([HOSTCTL, "--json", "info"]))
            host = info["host"].get("ipv4") or ""
        print("Ссылки содержат ключ доступа. Не публикуйте их.")
        print(make_links(host, service["environment"]["PROXY_SECRET"]))


if __name__ == "__main__":
    main()
