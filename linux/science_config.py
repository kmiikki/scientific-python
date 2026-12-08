"""Schema v1, conservative legacy migration, and stable per-user configuration.
No dependency solver. MatchSpec semantics are checked by Micromamba preflight.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import tempfile

class ConfigError(ValueError):
    pass

def shared(directory):
    directory=Path(directory)
    return directory/'shared' if (directory/'shared').is_dir() else directory.parent/'shared'

_package_report_spec = importlib.util.spec_from_file_location(
    'science_config_package_report', shared(Path(__file__).resolve().parent) / 'science_package_report.py'
)
_package_report = importlib.util.module_from_spec(_package_report_spec)
_package_report_spec.loader.exec_module(_package_report)
pytorch_backend = _package_report.pytorch_backend


def _pairs(items):
    value={}
    for key,item in items:
        if key in value:raise ConfigError('Duplicate JSON key: '+key)
        value[key]=item
    return value

def _plain_path(path):
    for item in [Path(path), *Path(path).parents]:
        if item.is_symlink(): raise ConfigError('Redirected configuration path refused: '+str(item))

def read_json(path):
    try:
        p=Path(path)
        _plain_path(p)
        if p.is_symlink() or not p.is_file():raise ConfigError('Configuration must be a regular file: '+str(p))
        return json.loads(p.read_text(encoding='utf-8-sig'),object_pairs_hook=_pairs,parse_constant=lambda x:(_ for _ in ()).throw(ConfigError('Invalid JSON constant: '+x)))
    except (OSError,UnicodeError,json.JSONDecodeError) as e:raise ConfigError('Cannot read JSON '+str(path)+': '+str(e)) from e

def spec_name(spec,channels=None):
    if not isinstance(spec,str) or not spec or spec!=spec.strip() or any(ord(c)<32 for c in spec):raise ConfigError('Package request must be a nonempty string without surrounding whitespace or control characters.')
    match=re.fullmatch(r'(?:(?P<channel>[^\s]+)::)?(?P<name>[A-Za-z0-9_][A-Za-z0-9_.-]*)(?P<tail>.*)',spec)
    if not match:raise ConfigError('Invalid package request: '+spec)
    if channels is not None and match['channel'] and match['channel'] not in channels:raise ConfigError('Package channel is not in Channels: '+spec)
    tail=match['tail']
    if tail and not (tail[0] in '[=<>!~ '):raise ConfigError('Invalid MatchSpec after package name: '+spec)
    quote=None;depth=0
    for c in tail:
        if c in "'\"":
            if quote==c:quote=None
            elif quote is None:quote=c
        elif quote is None:
            if c=='[':depth+=1
            elif c==']':depth-=1
            if depth not in (0,1):raise ConfigError('Unbalanced MatchSpec brackets: '+spec)
    if quote is not None or depth:raise ConfigError('Unbalanced MatchSpec quotes/brackets: '+spec)
    if tail and tail.strip() in ('=','==','>=','<=','>','<','!=','~=','[]'):raise ConfigError('Missing MatchSpec constraint: '+spec)
    # Attribute-qualified channels must be explicit too. Other native attributes are left to Micromamba.
    for channel in re.findall(r'(?:\[|,)\s*channel\s*=\s*[\'\"]?([^,\]\'\" ]+)',tail):
        if channels is not None and channel not in channels:raise ConfigError('Package channel is not in Channels: '+channel)
    return match['name'].lower()

def validate(value,directory):
    schema=read_json(shared(directory)/'science-release.schema.json')
    if not isinstance(value,dict) or set(value)!=set(schema['required']):raise ConfigError('Expected only SchemaVersion, Channels and ScientificPackages.')
    if type(value['SchemaVersion']) is not int or value['SchemaVersion']!=1:raise ConfigError('Unsupported SchemaVersion; expected integer 1.')
    for field in ('Channels','ScientificPackages'):
        values=value[field]
        if not isinstance(values,list) or not values or any(not isinstance(x,str) or not x or x!=x.strip() or any(ord(c)<32 for c in x) for x in values):raise ConfigError(field+' must be a nonempty list of nonempty strings.')
        if len(values)!=len(set(values)):raise ConfigError('Duplicate entry in '+field+'.')
    for channel in value['Channels']:
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_./-]*|https://[^\s\[\]<>]+',channel):raise ConfigError('Invalid channel name or HTTPS URL: '+channel)
    names={}
    for i,spec in enumerate(value['ScientificPackages']):
        name=spec_name(spec,value['Channels'])
        if name in names:raise ConfigError('Duplicate/conflicting package '+name+' at ScientificPackages['+str(i)+']; use one request per package.')
        names[name]=spec
    return value

def defaults(directory):
    return validate(read_json(shared(directory)/'science-release.default.json'),directory)

def active_path():
    return Path(os.environ.get('XDG_CONFIG_HOME',str(Path.home()/'.config')))/'scientific-python/science-release.json'

def package_list(path=None):
    return (Path(path) if path is not None else active_path()).absolute().with_name('packages.txt')


def package_list_text(specs):
    return ('# One Conda package request per line. Blank lines and lines starting with # are ignored.\n'
            '# Removing a line removes the request. Uninstall installed packages separately with Micromamba.\n'
            + ''.join(spec + '\n' for spec in specs)).encode('utf-8')


def selected_packages(value, directory, path):
    listing = package_list(path)
    _plain_path(listing)
    if not listing.exists():
        return value
    if not listing.is_file():
        raise ConfigError(f'Package list must be a regular file: {listing}')
    managed = _package_report.managed_requests()
    technical = [spec for spec in value['ScientificPackages'] if spec_name(spec) in managed]
    try:
        ordinary = list(_package_report.ordinary_requests(listing, lambda spec: spec_name(spec, value['Channels'])))
        return validate(dict(value, ScientificPackages=technical + ordinary), directory)
    except (OSError, ValueError) as error:
        raise ConfigError(f'Cannot use package list {listing}: {error}') from error


def prepare_package_list(directory, path=None):
    """Split the saved requests once. A published list always wins on retry."""
    path = Path(path) if path is not None else active_path()
    _plain_path(path)
    original = path.read_bytes() if path.exists() else None
    value = migrate(read_json(path), directory) if original is not None else defaults(directory)
    if original is not None and path.read_bytes() != original:
        raise ConfigError(f'Package configuration changed during migration: {path}')
    listing = package_list(path)
    _plain_path(listing)
    if not listing.exists():
        managed = _package_report.managed_requests()
        ordinary = [spec for spec in value['ScientificPackages'] if spec_name(spec) not in managed]
        atomic_write(listing, package_list_text(ordinary), create_only=True)
    effective = selected_packages(value, directory, path)
    if original is not None:
        managed = _package_report.managed_requests()
        technical = dict(value, ScientificPackages=[spec for spec in value['ScientificPackages']
                                                    if spec_name(spec) in managed])
        require_workflow(technical)
        if technical != value:
            atomic_write(path, (json.dumps(technical, indent=2, ensure_ascii=False) + '\n').encode(), expected=original)
    return effective


def restore_package_list(directory, path=None):
    path = Path(path) if path is not None else active_path()
    listing = package_list(path)
    managed = _package_report.managed_requests()
    ordinary = [spec for spec in defaults(directory)['ScientificPackages'] if spec_name(spec) not in managed]
    _plain_path(listing)
    if listing.exists():
        if not listing.is_file():
            raise ConfigError(f'Package list must be a regular file: {listing}')
        atomic_write(listing, package_list_text(ordinary), expected=listing.read_bytes())
    else:
        atomic_write(listing, package_list_text(ordinary), create_only=True)


def _foundation(old):
    for key in ('Python','Spyder','OpenCV','OpenCVMaxExclusive','FFmpeg','FFmpegMaxExclusive'):
        if key not in old or not isinstance(old[key],str) or not re.fullmatch(r'\d+(?:\.\d+){0,3}',str(old[key])):raise ConfigError('Legacy configuration has invalid/missing '+key+'.')
    arrow=old.get('ArrowVariant','cpu')
    if not isinstance(arrow,str) or not re.fullmatch(r'[A-Za-z0-9_*.-]+',arrow):raise ConfigError('Invalid legacy ArrowVariant.')
    return ['python='+old['Python'],'python_abi='+old['Python']+'=*_cp'+old['Python'].replace('.',''),'spyder='+old['Spyder'],'apache-arrow-proc=*='+arrow,"opencv[version='>="+old['OpenCV']+',<'+old['OpenCVMaxExclusive']+"',build='qt6*']","ffmpeg[version='>="+old['FFmpeg']+',<'+old['FFmpegMaxExclusive']+"',build='gpl*']"]

def migrate(value,directory):
    if not isinstance(value,dict):raise ConfigError('Configuration must be a JSON object.')
    if 'SchemaVersion' in value:return validate(value,directory)
    if not isinstance(value,dict) or not isinstance(value.get('ScientificPackages'),list):raise ConfigError('Legacy package list is missing; restore the original science-release.json. Installed packages cannot establish user intent.')
    packages=value['ScientificPackages']
    names={spec_name(x) for x in packages}
    result={'SchemaVersion':1,'Channels':value.get('Channels',['conda-forge']),'ScientificPackages':[x for x in _foundation(value) if spec_name(x) not in names]+packages}
    return validate(result,directory)

def atomic_write(path,content,expected=None,*,create_only=False):
    path=Path(path)
    _plain_path(path)
    if path.is_symlink():raise ConfigError('Refusing symlink configuration: '+str(path))
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.science-config-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(content);stream.flush();os.fsync(stream.fileno())
        mode=stat.S_IMODE(path.stat().st_mode)&0o777 if expected is not None and path.exists() else 0o600
        os.chmod(tmp,mode)
        if expected is not None:
            _plain_path(path)
            if path.read_bytes()!=expected:raise ConfigError('Configuration changed during review; no replacement was made. Start again.')
        if create_only:
            _plain_path(path)
            try:
                os.link(tmp, path)
                descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
            except FileExistsError:
                # A concurrent editor or initializer owns the published list.
                pass
        else:
            os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def _origin_known(path,root):
    receipt=Path(path).with_name('science-config-origins.json')
    value=read_json(receipt) if receipt.exists() or receipt.is_symlink() else {'SchemaVersion':1,'Roots':[]}
    if not isinstance(value,dict) or set(value)!={'SchemaVersion','Roots'} or value['SchemaVersion']!=1 or not isinstance(value['Roots'],list) or any(not isinstance(x,str) for x in value['Roots']):
        raise ConfigError('Invalid configuration origin record; restore the original configuration metadata. No environment changes started.')
    return receipt,value,str(Path(root).resolve())

def _bind_origin(path,root):
    if root is None:return
    receipt,value,key=_origin_known(path,root)
    if key not in value['Roots']:
        value['Roots'].append(key)
        atomic_write(receipt,(json.dumps(value,indent=2)+'\n').encode())

def initialize(directory,root=None,path=None,legacy=None,reviewer=None):
    """Never infer requested packages from installed package metadata."""
    directory=Path(directory);path=Path(path) if path is not None else active_path()
    existing=root is not None and (Path(root)/'envs/science').exists()
    if root is not None: _origin_known(path,root)
    if legacy is not None and not Path(legacy).is_file() and not path.exists(): raise ConfigError('Explicit legacy configuration is missing; migration stopped.')
    candidates=[path]
    if legacy is not None:candidates.append(Path(legacy))
    # Installed snapshots recover settings for an existing Science prefix.
    # A removed environment may leave this snapshot behind in its root.
    if existing or root is None:
        candidates.append(directory/'science-release.json')
    if existing:
        candidates.append(Path(root)/'share/scientific-python/science-release.json')
    source=next((p for p in candidates if p.exists() or p.is_symlink()),None)
    if source is None:
        if existing:raise ConfigError('Existing Science environment has no recoverable original configuration. Restore science-release.json; migration stopped and the environment was not changed.')
        value=defaults(directory)
    else:
        old=read_json(source);value=migrate(old,directory)
        if source==path and 'SchemaVersion' in old:
            if existing:
                _,origins,key=_origin_known(path,root)
                if key not in origins['Roots']:
                    previous=next((p for p in candidates[1:] if p.exists() or p.is_symlink()),None)
                    try:
                        matches = previous is not None and migrate(read_json(previous), directory) == value
                    except (ConfigError, OSError, ValueError):
                        matches = False
                    if not matches:
                        original = path.read_bytes()
                        validate(value, directory)
                        if (reviewer is None or reviewer(
                                f'Use the validated package requests from {path} for {root}/envs/science? [y/N]: '
                        ).strip().lower() not in ('yes', 'y')):
                            raise ConfigError('Existing Science environment has no matching original configuration for this active file. Select the validated configuration explicitly or restore its original science-release.json.')
                        if path.read_bytes() != original or read_json(path) != old:
                            raise ConfigError('Configuration changed during review. Retry with the current file.')
            _bind_origin(path,root)
            return value
        original=source.read_bytes();digest=hashlib.sha256(original).hexdigest()
        backup=path.parent/('science-release.legacy-'+digest+'.json')
        if backup.exists():
            if backup.is_symlink() or backup.read_bytes()!=original:raise ConfigError('Legacy backup collision: '+str(backup))
        else:atomic_write(backup,original)
    atomic_write(path,(json.dumps(value,indent=2,ensure_ascii=False)+'\n').encode('utf-8'))
    _bind_origin(path,root)
    return value


def recover_v3(directory, root, specs, history_requests, path=None):
    """Recover the archived, verified V3 intent when V3 had no config file."""
    path = Path(path) if path is not None else active_path()
    _plain_path(path)
    if path.exists():
        raise ConfigError('A saved configuration exists; verify its origin before replacing or migrating it.')
    old_names = {spec_name(spec) for spec in specs}
    if history_requests != old_names:
        raise ConfigError('The V3 request history differs from the archived defaults. Restore its original configuration or explicitly review the requests in a separate root.')
    value = defaults(directory)
    defaults_names = {spec_name(spec) for spec in value['ScientificPackages']}
    value['ScientificPackages'] += [spec for spec in specs if spec_name(spec) not in defaults_names]
    value = validate(value, directory)
    _origin_known(path, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
        temp.write((json.dumps(value, indent=2) + '\n').encode()); temp.flush(); os.fsync(temp.fileno())
        os.link(temp.name, path)  # Fails if a config appeared during review.
    _bind_origin(path, root)
    return value


def review_new_root_configuration(directory, root, existing_roots, reader=input, output=print, path=None):
    path = Path(path) if path is not None else active_path()
    _plain_path(path)
    if not path.exists():
        output('No active configuration. Starting with the release defaults.')
        return
    if package_list(path).exists():
        output(f'Fresh Science installation would use saved package list: {package_list(path)}')
        return
    original = path.read_bytes()
    value = migrate(read_json(path), directory)
    _, origins, selected = _origin_known(path, root)
    output('Fresh Science installation would use saved configuration: ' + str(path))
    output('Saved PyTorch choice: ' + pytorch_backend(value['ScientificPackages']).upper())
    if value == defaults(directory):
        return
    if (set(origins['Roots']) | set(existing_roots)) - {selected}:
        output('Reset unavailable: another installation may use this configuration. The saved configuration will be preserved.')
        return
    if reader('Reset saved package requests to release defaults (no PyTorch)? [y/N]: ').strip().lower() not in ('y', 'yes'):
        return
    backup = path.with_name('science-release.pre-reset-' + hashlib.sha256(original).hexdigest() + '.json')
    _plain_path(backup)
    if backup.exists():
        if backup.read_bytes() != original:
            raise ConfigError('Configuration backup collision: ' + str(backup))
    else:
        atomic_write(backup, original)
    atomic_write(path, (json.dumps(defaults(directory), indent=2) + '\n').encode(), expected=original)
    output('Previous package configuration saved to ' + str(backup))

def effective(directory,path=None):
    directory=Path(directory);path=Path(path) if path is not None else active_path()
    user=migrate(read_json(path),directory) if path.exists() or path.is_symlink() else defaults(directory)
    policy=read_json(directory/'science-installer-release.json')
    return dict(policy, **selected_packages(user, directory, path))

def require_workflow(config):
    required=('python','python_abi','spyder','apache-arrow-proc','opencv','ffmpeg')
    names={spec_name(s) for s in config['ScientificPackages']}
    missing=set(required)-names
    if missing:raise ConfigError('This installer phase requires foundation packages: '+', '.join(sorted(missing))+'. Configuration is preserved; no package changes started.')


def missing_release_packages(value,directory):
    validate(value,directory)
    names={spec_name(s,value['Channels']) for s in value['ScientificPackages']}
    return [s for s in defaults(directory)['ScientificPackages'] if spec_name(s) not in names]


def offer_data_defaults(directory, path=None, interactive=False, reviewer=None, output=print):
    """Offer the 0.9.6 data requests in the existing ordinary package list."""
    path = Path(path) if path is not None else active_path()
    listing = package_list(path)
    _plain_path(listing)
    original = listing.read_bytes()
    config = validate(read_json(path), directory)
    selected = selected_packages(config, directory, path)
    names = {spec_name(spec) for spec in selected['ScientificPackages']}
    additions = [name for name in ('h5py', 'structlog') if name not in names]
    if not additions:
        return
    output('Scientific Python data defaults available: ' + ', '.join(additions))
    if not interactive or (reviewer or input)('Add these requests to packages.txt? [y/N]: ').strip().lower() not in ('y', 'yes'):
        return
    validate(dict(selected, ScientificPackages=selected['ScientificPackages'] + additions), directory)
    newline = b'\r\n' if b'\r\n' in original else b'\n'
    separator = newline if original and not original.endswith(b'\n') else b''
    appended = newline.join(name.encode('ascii') for name in additions) + newline
    atomic_write(listing, original + separator + appended, expected=original)


def offer_release_packages(directory,path=None,interactive=False,reviewer=None,output=print,*,managed_only=False):
    """Offer additions and replacements of byte-for-byte historical defaults."""
    path=Path(path) if path is not None else active_path()
    _plain_path(path)
    original=path.read_bytes()
    value=validate(read_json(path),directory)
    if path.read_bytes()!=original:raise ConfigError('Configuration changed while reading; start again.')
    missing=[] if managed_only else missing_release_packages(value,directory)
    current={spec_name(spec):spec for spec in defaults(directory)['ScientificPackages']}
    previous=read_json(shared(directory)/'science-release-previous-defaults.json')
    replacements={spec:current[spec_name(spec)] for spec in value['ScientificPackages']
                  if spec in previous and spec_name(spec) in current and current[spec_name(spec)]!=spec}
    if not missing and not replacements:
        if not managed_only:
            output('Release defaults: all default package names are requested; user constraints/channels are retained.')
        return value
    if missing:
        output('Release-default requests absent from your configuration: '+', '.join(missing))
    for old,new in replacements.items():
        output('Changed release default: '+old+' -> '+new)
    output('Custom requests, constraints and channels are retained.')
    if not interactive:
        output('Non-interactive: configuration preserved; release-default differences remain.')
        return value
    answer=(reviewer or input)('Apply these release-default changes to your configuration? [y/N]: ')
    if str(answer).strip().lower() not in ('y','yes'):
        output('Configuration preserved; installation/verification will use your effective configuration, with the release-default difference reported separately.')
        return value
    candidate=dict(value,ScientificPackages=[replacements.get(spec,spec) for spec in value['ScientificPackages']]+missing)
    validate(candidate,directory)
    atomic_write(path,(json.dumps(candidate,indent=2,ensure_ascii=False)+'\n').encode('utf-8'),expected=original)
    output('Approved defaults written to configuration. The package transaction still requires separate approval.')
    return candidate


def choose_pytorch_request(directory, choice, path=None, expected=None):
    """Save the optional request and a copy of the exact previous configuration."""
    if choice not in ('cpu', 'cuda', 'remove'):
        raise ConfigError('Unknown PyTorch selection.')
    path = Path(path) if path is not None else active_path()
    _plain_path(path)
    original = path.read_bytes()
    value = validate(read_json(path), directory)
    if (expected is not None and original != expected) or path.read_bytes() != original:
        raise ConfigError('Configuration changed during review; start again.')
    packages = value['ScientificPackages']
    torch_specs = [spec for spec in packages if spec_name(spec) in _package_report.PYTORCH_REQUESTS]
    if choice == 'remove':
        selected = [spec for spec in packages if spec not in torch_specs]
    else:
        current = pytorch_backend(torch_specs)
        if current == choice:
            return None
        if any(spec_name(spec) != 'pytorch' for spec in torch_specs):
            raise ConfigError('Remove the previous PyTorch add-on request before selecting a different backend.')
        build = choice + '*'
        if not torch_specs:
            selected = [*packages, f"pytorch[build='{build}']"]
        else:
            spec = torch_specs[0]
            match = _package_report.PYTORCH_BUILD_ATTRIBUTE.search(spec)
            if match and match['build'] in ('cpu*', 'cuda*'):
                chosen = spec[:match.start('build')] + build + spec[match.end('build'):]
            elif match or re.search(r'(?:\[|,)\s*build\s*=', spec) or _package_report.PYTORCH_POSITIONAL_BUILD.search(spec):
                raise ConfigError('The PyTorch request has an explicit build constraint. Review it before switching backends.')
            elif spec.endswith(']'):
                chosen = spec[:-1] + f",build='{build}']"
            else:
                chosen = spec + f"[build='{build}']"
            selected = [chosen if item == spec else item for item in packages]
    if selected == packages:
        return None
    candidate = validate(dict(value, ScientificPackages=selected), directory)
    require_workflow(candidate)
    digest = hashlib.sha256(original).hexdigest()
    backup = path.with_name('science-release.optional-' + digest + '.json')
    _plain_path(backup)
    if backup.exists():
        if not backup.is_file() or backup.read_bytes() != original:
            raise ConfigError('Optional-package backup collision: ' + str(backup))
    else:
        atomic_write(backup, original)
    atomic_write(path, (json.dumps(candidate, indent=2, ensure_ascii=False) + '\n').encode('utf-8'), expected=original)
    return backup
