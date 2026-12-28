#!/usr/bin/env python3
"""检测、安装并导入 douyin-open-cli；已安装则跳过。"""
import argparse, json, os, shutil, subprocess as sp, sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS = SKILL_DIR / 'assets'
CDN = 'https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli'


def find_cli():
    exe = shutil.which('douyin-open-cli')
    if exe:
        return exe
    if os.name == 'nt':
        local = os.environ.get('LOCALAPPDATA') or (Path.home() / 'AppData/Local')
        for p in [Path(local) / 'douyin-open-cli/bin/douyin-open-cli.exe',
                  Path(local) / 'douyin-open-cli/bin/douyin-open-cli']:
            if p.is_file():
                return str(p)
    else:
        for p in [Path.home() / '.local/bin/douyin-open-cli', Path('/opt/homebrew/bin/douyin-open-cli'), Path('/usr/local/bin/douyin-open-cli')]:
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
    return None


def version(exe):
    try:
        r = sp.run([exe, '--version'], capture_output=True, text=True, timeout=25)
        return (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr).strip() else ''
    except Exception as e:
        return 'ERR:' + str(e)[:80]


def host_skills_dir(agent):
    if os.environ.get('DOUYIN_OPEN_CLI_SKILLS_DIR'):
        return Path(os.environ['DOUYIN_OPEN_CLI_SKILLS_DIR']).expanduser()
    a = (agent or '').lower()
    if a == 'workbuddy':
        return Path.home() / '.workbuddy/skills'
    if a == 'codex':
        codex = os.environ.get('CODEX_HOME')
        return Path(codex) / 'skills' if codex else Path.home() / '.codex/skills'
    if a == '豆包':
        return Path.home() / '.agents/skills'
    return Path.home() / ('.workbuddy/skills' if Path.home().joinpath('.workbuddy').exists() else '.agents/skills')


def import_skill(host_dir, installed_dir):
    src = Path(installed_dir) / 'douyin-open-cli'
    dst = Path(host_dir) / 'douyin-open-cli'
    if (dst / 'SKILL.md').is_file():
        return True, f'已在宿主技能目录：{dst}'
    if dst.exists() or dst.is_symlink():
        return False, f'目标目录已存在，保留原内容：{dst}'
    if not (src / 'SKILL.md').is_file():
        return False, f'未找到安装后的技能目录：{src}'
    if src.resolve() == dst.resolve():
        return True, f'已在宿主技能目录：{dst}'
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst)
    same = all(f.read_bytes() == (dst / f.relative_to(src)).read_bytes()
               for f in src.rglob('*') if f.is_file())
    return same, f'已导入技能：{dst}（校验一致={same}）'


def run_installer(host_dir, add_to_path, force):
    if os.name == 'nt':
        script = ASSETS / 'install.ps1'
        if not script.is_file():
            tmp = Path(os.environ.get('TEMP', '.')) / 'douyin-open-cli-install.ps1'
            sp.run(['curl.exe', '-fsSL', '--max-time', '90', f'{CDN}/install.ps1', '-o', str(tmp)], check=True)
            script = tmp
        cmd = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script),
               '-SkillsDir', str(host_dir)]
        if add_to_path:
            cmd.append('-AddToPath')
        if force:
            cmd.append('-Force')
    else:
        script = ASSETS / 'install.sh'
        if not script.is_file():
            tmp = Path('/tmp/douyin-open-cli-install.sh')
            sp.run(['curl', '-fsSL', '--max-time', '90', f'{CDN}/install.sh', '-o', str(tmp)], check=True)
            script = tmp
        cmd = ['/bin/sh', str(script), '--skills-dir', str(host_dir)]
        if add_to_path:
            print('请将 ~/.local/bin 加入 PATH，当前任务自动使用完整路径。')
        if force:
            cmd.append('--force')
    r = sp.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='ignore')
    return r.returncode, (r.stdout + '\n' + r.stderr).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--agent', default='workbuddy')
    ap.add_argument('--add-to-path', action='store_true')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--check-auth', action='store_true', default=True)
    args = ap.parse_args()

    host_dir = host_skills_dir(args.agent)
    exe = find_cli()
    result = {'agent': args.agent, 'host_skills_dir': str(host_dir), 'action': 'SKIP'}
    if exe:
        result['cli'] = exe
        result['version'] = version(exe)
        print('SKIP  douyin-open-cli 已安装：', exe, result['version'], flush=True)
    else:
        print('INSTALL 未检测到 douyin-open-cli，开始安装…', flush=True)
        code, out = run_installer(host_dir, args.add_to_path, args.force)
        result['install_exit'] = code
        result['install_log'] = out[-2000:]
        if code != 0:
            print('INSTALL FAILED\n' + out[-1500:], flush=True)
            json.dump(result, sys.stdout, ensure_ascii=False, indent=1)
            return 1
        exe = find_cli()
        result['cli'] = exe
        result['version'] = version(exe) if exe else ''
        if not exe:
            print('安装后仍找不到可执行文件，请检查 ~/.local/bin 或 Windows 本地安装目录。')
            return 1
        print('INSTALL OK', exe, result['version'], flush=True)

    ok, msg = import_skill(host_dir, Path.home() / '.agents/skills')
    result['skill_import'] = msg
    print('IMPORT', msg, flush=True)

    if args.check_auth and exe:
        try:
            r = sp.run([exe, 'auth', 'status'], capture_output=True, text=True, timeout=30)
            text = (r.stdout or r.stderr).strip()
            result['auth_status'] = text[:1500]
            print('AUTH', text[:500].replace('\n', ' | '), flush=True)
        except Exception as e:
            result['auth_status'] = 'ERR:' + str(e)[:120]
            print('AUTH CHECK FAILED', result['auth_status'], flush=True)
    json.dump(result, open(SKILL_DIR / '.workbuddy_cache' / 'setup_cli.json', 'w', encoding='utf-8')
              if (SKILL_DIR / '.workbuddy_cache').is_dir() else open(os.devnull, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
