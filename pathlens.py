"""Read-only Codex MCP path checks and privacy-preserving change reports."""

import hashlib
import json
import os
import re
import stat
import tempfile
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

VERSION = '0.5.0'
HISTORY_LIMIT = 20
STATES = {'error': '发现异常', 'review': '待确认', 'ok': '路径可用', 'skip': '已跳过'}
# Severity, observation, next action. Reports contain only these fixed phrases.
RULES = {
    'file': ('ok', '文件存在', '检查了文件类型，实际启动还取决于权限和依赖。'),
    'dir': ('ok', '目录存在', '工作目录可访问。'),
    'path': ('ok', '当前 PATH 可找到命令', '若仍启动失败，请对照 Codex 进程中的 PATH。'),
    'wrapper': ('review', '找到命令脚本', '请核对启动器是否支持 .cmd 或 .bat 脚本。'),
    'unknown': ('review', '当前 PATH 未找到命令', '检查安装位置和 Codex 使用的 PATH，或填写程序绝对路径。'),
    'missing': ('error', '路径不存在', '核对更新后的安装路径；如已迁移，请检查配置中是否保留了旧版本目录。'),
    'wrong_file': ('error', '需要文件', '请将路径指向具体文件。'),
    'wrong_dir': ('error', '需要目录', '请将 cwd 指向可访问的文件夹。'),
    'relative': ('review', '相对路径', '路径取决于启动目录，请在 Codex 使用的工作目录中确认。'),
    'variable': ('review', '包含变量或用户目录缩写', '请核对启动器是否会展开变量，以及变量在 Codex 环境中是否存在。'),
    'external': ('review', '网络或设备路径', '仅检查本地文件，请手动确认该位置。'),
    'denied': ('review', '无法读取', '请核对访问权限或磁盘状态。'),
    'remote': ('skip', '远程 MCP 服务', '只识别了远程配置，连接及认证状态需要单独验证。'),
    'disabled': ('skip', '配置中已禁用', '如需使用该服务，请先核对 enabled 设置。'),
    'invalid': ('error', '字段格式有误', '请检查配置字段的类型和内容，command 与 url 应只填写其中一个。'),
    'script': ('ok', '脚本文件存在', '仅核对了参数中明确指定的脚本路径。'),
}


EN_STATES = {'error': 'Issue', 'review': 'Review', 'ok': 'Available', 'skip': 'Skipped'}
EN_RULES = {
    'file': ('File found', 'Startup also depends on permissions and installed dependencies.'),
    'dir': ('Directory found', 'The working directory is accessible.'),
    'path': ('Found on PATH', 'If startup fails, check the PATH used by Codex.'),
    'wrapper': ('Command script found', 'Check whether the launcher supports .cmd and .bat scripts.'),
    'unknown': ('Command missing from PATH', 'Check the installation and Codex PATH, or use an absolute path.'),
    'missing': ('Path missing', 'Check whether the configuration still points to a previous installation.'),
    'wrong_file': ('Expected a file', 'Point the entry to a file.'),
    'wrong_dir': ('Expected a directory', 'Set cwd to an accessible folder.'),
    'relative': ('Relative path', 'Verify the working directory used by Codex.'),
    'variable': ('Variable or home alias', 'Check variable expansion and values in the Codex environment.'),
    'external': ('Network or device path', 'Verify this location manually.'),
    'denied': ('Unable to read', 'Check permissions and disk availability.'),
    'remote': ('Remote MCP server', 'Check connectivity and authentication separately.'),
    'disabled': ('Disabled', 'Check the enabled setting if this service is needed.'),
    'invalid': ('Invalid field', 'Check field types and specify exactly one of command and url.'),
    'script': ('Entry script found', 'Only the direct script argument was checked.'),
}


def rule(code, english=False):
    return EN_RULES[code] if english else RULES[code][1:]


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Check:
    field: str
    code: str
    value: str = ''

    @property
    def severity(self):
        return RULES[self.code][0]


@dataclass
class Service:
    name: str
    checks: list[Check]

    @property
    def state(self):
        return min((c.severity for c in self.checks), key=list(STATES).index)


def default_config():
    return Path(os.getenv('CODEX_HOME') or Path.home() / '.codex') / 'config.toml'


def check_path(field, raw):
    if not isinstance(raw, str) or not raw.strip() or any(c in raw for c in '\r\n\x00'):
        return Check(field, 'invalid')
    if raw.startswith(('\\\\', '//')):
        return Check(field, 'external')
    if raw.startswith('~') or re.search(r'%[^%]+%|\$[\w{]', raw):
        return Check(field, 'variable', raw)
    path = Path(raw)
    if not path.is_absolute():
        if field == 'command' and re.fullmatch(r'[\w.+-]+', raw) and raw not in ('.', '..'):
            return find_command(raw)
        return Check(field, 'relative', raw)
    try:
        mode = path.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return Check(field, 'missing', raw)
    except OSError:
        return Check(field, 'denied', raw)
    if field == 'cwd':
        code = 'dir' if stat.S_ISDIR(mode) else 'wrong_dir'
    elif not stat.S_ISREG(mode):
        code = 'wrong_file'
    elif field.startswith('args['):
        code = 'script'
    elif path.suffix.lower() in {'.cmd', '.bat'}:
        code = 'wrapper'
    else:
        code = 'file'
    return Check(field, code, raw)


def find_command(name):
    # Never run a configured command or search the application's working directory implicitly.
    suffixes = [''] if Path(name).suffix or os.name != 'nt' else ['.exe', '.com', '.bat', '.cmd']
    for folder in os.get_exec_path():
        folder = folder.strip('"')
        if folder.startswith(('\\\\', '//')) or not Path(folder).is_absolute():
            continue
        for suffix in suffixes:
            candidate = Path(folder) / (name + suffix)
            try:
                found = candidate.is_file()
            except OSError:
                continue
            if found:
                code = 'wrapper' if candidate.suffix.lower() in {'.cmd', '.bat'} else 'path'
                return Check('command', code, str(candidate))
    return Check('command', 'unknown', name)


def inspect_service(config):
    if not isinstance(config, dict):
        return [Check('mcp_servers', 'invalid')]
    if type(config.get('enabled', True)) is not bool:
        return [Check('enabled', 'invalid')]
    if not config.get('enabled', True):
        return [Check('enabled', 'disabled')]
    if 'url' in config:
        url = config['url']
        if 'command' in config or not isinstance(url, str) or not url.strip():
            return [Check('url', 'invalid')]
        return [Check('url', 'remote')]
    checks = [check_path('command', config.get('command'))]
    if 'cwd' in config:
        checks.append(check_path('cwd', config['cwd']))
    args = config.get('args', [])
    if not isinstance(args, list) or not all(isinstance(v, str) for v in args):
        checks.append(Check('args', 'invalid'))
    elif args and isinstance(config.get('command'), str):
        # Only a direct interpreter entry point is necessarily an input file.
        interpreter = Path(config['command']).stem.lower()
        if interpreter in {'node', 'python', 'python3', 'deno', 'bun'} and Path(args[0]).suffix.lower() in {
            '.py', '.pyw', '.js', '.mjs', '.cjs', '.ts'
        } and '://' not in args[0]:
            script = check_path('args[0]', args[0])
            if script.code == 'relative' and any(c.code == 'dir' for c in checks):
                relative = Path(args[0])
                if not relative.anchor:
                    script = check_path('args[0]', str(Path(config['cwd']) / relative))
            checks.append(script)
    return checks


def scan(source, english=False):
    try:
        data = tomllib.loads(source.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        raise ConfigError('Select a Codex config.toml file to begin.' if english else '找不到配置文件，请选择 Codex 的 config.toml。') from None
    except OSError:
        raise ConfigError('Check the file location and access permissions.' if english else '无法读取文件，请检查文件位置与访问权限。') from None
    except UnicodeError:
        raise ConfigError('Select a UTF-8 encoded TOML file.' if english else '请使用 UTF-8 编码的 TOML 文件。') from None
    except (RecursionError, ValueError) as error:
        match = re.search(r'line (\d+), column (\d+)', str(error))
        if english:
            location = f' at line {match[1]}, column {match[2]}' if match else ''
            raise ConfigError(f'Invalid TOML{location}.') from None
        where = f'第 {match[1]} 行第 {match[2]} 列' if match else '文件内容'
        raise ConfigError(f'TOML 格式错误，请检查{where}。') from None
    servers = data.get('mcp_servers', {})
    if not isinstance(servers, dict):
        raise ConfigError('Expected a TOML table such as [mcp_servers.example].' if english else 'mcp_servers 应为 TOML 表，请检查 [mcp_servers.服务名]。')
    return [Service(name, inspect_service(config)) for name, config in servers.items()]


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def data_dir():
    return Path(os.getenv('LOCALAPPDATA') or Path.home()) / 'MCP-PathLens'


def baseline_path(source):
    return data_dir() / (digest(os.path.normcase(str(source.absolute()))) + '.json')


def snapshot(services):
    return {digest(s.name): {c.field: [c.code, digest(c.value)] for c in s.checks} for s in services}


def write_text(target, text):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as output:
        temp = Path(output.name)
    try:
        temp.write_text(text, encoding='utf-8')
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def validate_snapshot(entry):
    datetime.fromisoformat(entry['time'])
    items = entry['items']
    if not isinstance(items, dict):
        raise ValueError
    for key, fields in items.items():
        if not re.fullmatch('[0-9a-f]{64}', key) or not isinstance(fields, dict) or not fields:
            raise ValueError
        for field, (code, fingerprint) in fields.items():
            if field not in {'command', 'cwd', 'args', 'args[0]', 'enabled', 'url', 'mcp_servers'}:
                raise ValueError
            if code not in RULES or not re.fullmatch('[0-9a-f]{64}', fingerprint):
                raise ValueError
    return {'time': entry['time'], 'items': items}


def read_history(source):
    """Keep the latest snapshot in the original v1 layout for compatibility."""
    try:
        data = json.loads(baseline_path(source).read_text(encoding='utf-8'))
        if data['version'] != 1 or not isinstance(data.get('older', []), list):
            raise ValueError
        return [validate_snapshot(data)] + [validate_snapshot(e) for e in data.get('older', [])]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise ConfigError('基准不可读，请检查本地历史文件。') from None


def save_baseline(source, services):
    target = baseline_path(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Lock a stable sibling while replacing the JSON, so simultaneous saves keep both records.
    with target.with_suffix('.lock').open('a+b') as lock:
        if os.name == 'nt':
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        history = read_history(source)
        data = {'version': 1, 'time': datetime.now().isoformat(timespec='microseconds'),
                'items': snapshot(services), 'older': history[:HISTORY_LIMIT - 1]}
        write_text(target, json.dumps(data))


def read_baseline(source):
    try:
        history = read_history(source)
    except ConfigError as error:
        return str(error), None
    if not history:
        return '未设置基准', None
    entry = history[0]
    return datetime.fromisoformat(entry['time']).strftime('%Y-%m-%d %H:%M:%S'), entry['items']


def compare(services, previous, english=False):
    if previous is None:
        return {}, 0
    current = snapshot(services)
    changes = {}
    for service in services:
        key = digest(service.name)
        if key not in previous:
            changes[service.name] = ['New service' if english else '新增服务']
            continue
        old, new = previous[key], current[key]
        lines = []
        for field in sorted(old.keys() | new.keys()):
            if field not in old:
                lines.append(f'{field} added' if english else f'{field} 新增')
            elif field not in new:
                lines.append(f'{field} no longer checked' if english else f'{field} 不再参与检查')
            elif old[field] != new[field]:
                before, after = old[field][0], new[field][0]
                if before != after:
                    lines.append(f'{field}  {rule(before, english)[0]} → {rule(after, english)[0]}')
                else:
                    lines.append(f'{field} path changed' if english else f'{field} 路径已变化')
        if lines:
            changes[service.name] = lines
    return changes, len(previous.keys() - current.keys())


def report(services, previous, english=False):
    changes, removed = compare(services, previous, english)
    states = EN_STATES if english else STATES
    if english:
        lines = [f'# MCP PathLens {VERSION} · Codex path check', '',
                 'Local paths only. No services started or endpoints tested.', '',
                 f'{len(services)} services in file order.']
    else:
        lines = [f'# MCP PathLens {VERSION} · Codex 路径检查', '',
                 '范围：当前 TOML 中的 MCP 配置与本地路径。未启动服务或测试网络。', '',
                 f'共 {len(services)} 个服务。编号按配置文件顺序生成。']
    if previous is not None:
        lines.append(f'New or changed: {len(changes)}. Removed: {removed}.' if english else
                     f'与基准相比，新增或变化 {len(changes)} 个，移除 {removed} 个。')
    for index, service in enumerate(services, 1):
        lines.extend(['', f'## S{index:02} · {states[service.state]}', ''])
        for check in service.checks:
            title, action = rule(check.code, english)
            lines.append(f'- {check.field} · {title}')
            if check.severity in ('error', 'review'):
                lines.append(f'  - {action}')
        for change in changes.get(service.name, []):
            lines.append(f'- Δ {change}')
    return '\n'.join(lines) + '\n'
