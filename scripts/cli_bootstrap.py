#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检测、按需安装并导入 douyin-open-cli 及其配套 Skill。

行为规则：
- 若当前环境已能找到可执行的 douyin-open-cli，跳过安装（skipped_install=True）。
- 若已安装 CLI 但指定 --skills-dir 下缺少配套 Skill，优先从默认 Skill 目录复制导入，不重装二进制。
- 仅当找不到 CLI 二进制时，从官方 CDN 下载 install.ps1 / install.sh 执行安装（含 -SkillsDir/--skills-dir 导入 Skill）。
- 输出干净的 JSON（不输出 open_id、token 或任何凭据），供调用方决定下一步是否需要扫码登录。
"""
import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

CDN_BASE = 'https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli'


def candidate_paths():
    paths = []
    for name in ('douyin-open-cli', 'douyin-open-cli.exe'):
        w = shutil.which(name)
        if w:
            paths.append(Path(w))
    if platform.system() == 'Windows':
        local = os.environ.get('LOCALAPPDATA')
        if local:
            paths.append(Path(local) / 'douyin-open-cli' / 'bin' / 'douyin-open-cli.exe')
    else:
        paths.append(Path.home() / '.local' / 'bin' / 'douyin-open-cli')
        paths.append(Path('/usr/local/bin/douyin-open-cli'))
    seen, out = set(), []
    for p in paths:
        s = str(p)
        if s not in seen:
            seen.add(s)
            out.append(p)
    return out


def find_binary():
    for p in candidate_paths():
        if p.is_file():
            try:
                r = subprocess.run([str(p), '--version'], capture_output=True, text=True, timeout=30)
                if r.returncode == 0:
                    return str(p.resolve()), (r.stdout or r.stderr).strip()
            except Exception:
                pass
    return None, None


def default_skill_sources():
    return [
        Path.home() / '.agents' / 'skills' / 'douyin-open-cli',
        Path.home() / '.codex' / 'skills' / 'douyin-open-cli',
    ]


def import_skill_into(skills_dir):
    if not skills_dir:
        return None, False
    target = Path(skills_dir).expanduser().resolve() / 'douyin-open-cli'
    target_skill = target / 'SKILL.md'
    if target_skill.is_file():
        return str(target), False
    for src in default_skill_sources():
        if (src / 'SKILL.md').is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(str(src), str(target), dirs_exist_ok=True)
            return str(target), True
    return str(target), False


def run_installer(skills_dir, bin_dir=None):
    tmp = Path(tempfile.mkdtemp(prefix='douyin_cli_install_'))
    system = platform.system()
    if system == 'Windows':
        inst = tmp / 'install.ps1'
        url = f'{CDN_BASE}/install.ps1'
        urllib.request.urlretrieve(url, str(inst))
        shell = 'powershell.exe' if shutil.which('powershell.exe') else 'pwsh'
        argv = [shell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(inst), '-AddToPath']
        if skills_dir:
            argv += ['-SkillsDir', str(Path(skills_dir).expanduser().resolve())]
        if bin_dir:
            argv += ['-BinDir', str(Path(bin_dir).expanduser().resolve())]
    else:
        inst = tmp / 'install.sh'
        url = f'{CDN_BASE}/install.sh'
        urllib.request.urlretrieve(url, str(inst))
        argv = ['sh', str(inst)]
        if skills_dir:
            argv += ['--skills-dir', str(Path(skills_dir).expanduser().resolve())]
        if bin_dir:
            argv += ['--bin-dir', str(Path(bin_dir).expanduser().resolve())]
    r = subprocess.run(argv, capture_output=True, text=True, timeout=600)
    return r.returncode, (r.stdout or '')[-2000:], (r.stderr or '')[-2000:]


def get_auth_status(cli_path):
    try:
        r = subprocess.run([cli_path, 'auth', 'status'], capture_output=True, text=True, timeout=40)
        j = json.loads(r.stdout)
        d = j.get('data') or {}
        return {
            'logged_in': bool(d.get('logged_in')),
            'credential_status': d.get('credential_status'),
            'token_expired': d.get('token_expired'),
            'reauthorization_required': d.get('reauthorization_required'),
            'missing_scopes': d.get('missing_scopes'),
        }
    except Exception as e:
        return {'error': str(e)}


def main():
    ap = argparse.ArgumentParser(description='Ensure douyin-open-cli installed and its Skill imported.')
    ap.add_argument('--skills-dir', default=None, help='Current agent user skill directory (to import companion douyin-open-cli Skill).')
    ap.add_argument('--bin-dir', default=None, help='Optional custom binary install directory.')
    ap.add_argument('--check-only', action='store_true', help='Only inspect; never download or install.')
    args = ap.parse_args()

    cli_path, version = find_binary()
    skipped_install = cli_path is not None
    install_rc = None
    install_err = None

    if cli_path is None and not args.check_only:
        install_rc, _out, err = run_installer(args.skills_dir, args.bin_dir)
        cli_path, version = find_binary()
        if cli_path is None:
            install_err = f'Installer exit={install_rc}; CLI still not found. stderr tail: {err}'

    skill_path = None
    skill_just_imported = False
    if cli_path is not None:
        skill_path, skill_just_imported = import_skill_into(args.skills_dir)

    auth = get_auth_status(cli_path) if cli_path else None

    if cli_path is None:
        next_action = 'install_failed'
    elif not auth.get('logged_in'):
        # 票据可能只是过期；按官方规则业务命令发送前会自动尝试续期一次。
        next_action = 'try_business_refresh_then_qr_login_if_AUTH_REQUIRED'
    else:
        next_action = 'ready'

    result = {
        'installed': cli_path is not None,
        'skipped_install': skipped_install,
        'cli_path': cli_path,
        'version': version,
        'skills_dir': str(Path(args.skills_dir).expanduser().resolve()) if args.skills_dir else None,
        'companion_skill_path': skill_path,
        'companion_skill_imported_now': skill_just_imported,
        'auth': auth,
        'next_action': next_action,
        'error': install_err,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if cli_path is not None else 1)


if __name__ == '__main__':
    main()
