"""Verify Python import provenance and science data formats on the selected prefix."""
import argparse
import importlib
from importlib.metadata import version
import importlib.util
import io
import json
import logging
from pathlib import Path
import platform
import site
import sys
import tempfile


MODULES = ('numpy', 'scipy', 'pandas', 'matplotlib', 'cv2', 'h5py', 'serial',
           'spyder', 'spyder_kernels', 'jupyterlab', 'jupyter_client', 'ipykernel', 'structlog')


class ExternalOrigin(ValueError):
    def __init__(self, module, origins):
        self.module = module
        self.origins = origins
        super().__init__('External import origin for ' + module)


def spec_origins(spec):
    origins = []
    if spec.origin not in (None, 'built-in', 'frozen'):
        origins.append(Path(spec.origin).resolve())
    origins.extend(Path(p).resolve() for p in (spec.submodule_search_locations or ()))
    return tuple(dict.fromkeys(origins))


def managed_import(name, prefix):
    """Verify the import candidate before executing its module code."""
    spec = importlib.util.find_spec(name)
    if spec is None:
        raise ModuleNotFoundError(name)
    prefix = Path(prefix).resolve()
    origins = spec_origins(spec)
    if not origins or any(not p.is_relative_to(prefix) for p in origins):
        raise ExternalOrigin(name, origins)
    module = importlib.import_module(name)
    paths = spec_origins(module.__spec__)
    paths += tuple(Path(p).resolve() for p in getattr(module, '__path__', ()))
    file = getattr(module, '__file__', None)
    if file:
        paths += (Path(file).resolve(),)
    if not paths or any(not p.is_relative_to(prefix) for p in paths):
        raise ExternalOrigin(name, tuple(dict.fromkeys(paths)))
    return module


def user_site_disabled():
    paths = site.getusersitepackages()
    user_site = Path(paths).resolve() if paths else None
    return site.ENABLE_USER_SITE is False and all(Path(p).resolve() != user_site for p in sys.path)


def hdf5_probe(path, prefix, *, latest=False):
    np = managed_import('numpy', prefix)
    h5py = managed_import('h5py', prefix)
    data = np.arange(360, dtype=np.int32).reshape(6, 5, 12)
    options = {'libver': 'latest'} if latest else {}
    with h5py.File(path, 'x', **options) as output:
        dataset = output.create_dataset('temperature', data=data[:2], maxshape=(None, 5, 12),
                                        chunks=(2, 5, 6), compression='gzip', compression_opts=4,
                                        shuffle=True, fletcher32=True)
        dataset.resize(data.shape)
        dataset[2:] = data[2:]
        output.attrs['instrument'] = 'synthetic-thermal'
        dataset.attrs['unit'] = 'count'
        format_bounds = output.libver
    with h5py.File(path, 'r') as reopened:
        data_set = reopened['temperature']
        np.testing.assert_array_equal(data_set[...], data)
        np.testing.assert_array_equal(data_set[3], data[3])
        np.testing.assert_array_equal(data_set[1:5:2, 2:5, 4:10], data[1:5:2, 2:5, 4:10])
        if (data_set.chunks != (2, 5, 6) or data_set.maxshape != (None, 5, 12)
                or data_set.compression != 'gzip' or data_set.compression_opts != 4
                or not data_set.shuffle or not data_set.fletcher32
                or data_set.attrs['unit'] != 'count' or reopened.attrs['instrument'] != 'synthetic-thermal'):
            raise ValueError('HDF5 filters, attributes or dimensions disagree.')
    return {'numpy': np.__version__, 'numpy_origin': str(Path(np.__file__).resolve().relative_to(prefix)),
            'h5py': h5py.__version__, 'h5py_origin': str(Path(h5py.__file__).resolve().relative_to(prefix)),
            'runtime_hdf5': h5py.version.hdf5_version,
            'build_hdf5': '.'.join(map(str, h5py.version.hdf5_built_version_tuple)),
            'requested_format': 'latest' if latest else 'default', 'writer_format_bounds': format_bounds,
            'shape': data.shape, 'checked_values': int(data.size)}


def structlog_probe(prefix):
    structlog = managed_import('structlog', prefix)
    target = io.StringIO()
    logger = logging.Logger('science-acceptance')
    logger.addHandler(logging.StreamHandler(target))
    wrapped = structlog.wrap_logger(logger, wrapper_class=structlog.stdlib.BoundLogger,
                                    processors=[structlog.stdlib.add_log_level, structlog.processors.JSONRenderer()])
    wrapped.bind(instrument='synthetic-thermal', run_id=6).info('measurement', value=42)
    value = json.loads(target.getvalue())
    expected = {'instrument': 'synthetic-thermal', 'run_id': 6, 'value': 42,
                'event': 'measurement', 'level': 'info'}
    if value != expected:
        raise ValueError('Structured log does not match expected context and event.')
    return {'version': version('structlog'),
            'origin': str(Path(structlog.__file__).resolve().relative_to(prefix)), 'record': value}


def acceptance(prefix, folder, *, torch=False):
    prefix = Path(prefix).resolve()
    report = {'python': platform.python_version(), 'platform': sys.platform, 'checks': {}}
    checks = report['checks']
    if Path(sys.prefix).resolve() != prefix:
        return {**report, 'success': False, 'error': 'Wrong Python prefix'}
    checks['user_site'] = {'status': 'PASS' if user_site_disabled() else 'FAIL'}
    for name in MODULES + (('torch',) if torch else ()):
        try:
            module = managed_import(name, prefix)
            checks[name] = {'status': 'PASS', 'origins': [str(p.relative_to(prefix)) for p in spec_origins(module.__spec__)]}
        except ExternalOrigin as error:
            checks[name] = {'status': 'FAIL', 'reason': 'external-origin',
                            'origins': [str(p) for p in error.origins]}
        except Exception as error:
            checks[name] = {'status': 'FAIL', 'reason': type(error).__name__}
    if not torch:
        checks['torch'] = {'status': 'SKIP', 'reason': 'PyTorch acceptance not requested'}
    for label, probe in {
        'hdf5_default': lambda: hdf5_probe(folder / 'default.h5', prefix),
        'hdf5_latest': lambda: hdf5_probe(folder / 'latest.h5', prefix, latest=True),
        'structlog_json': lambda: structlog_probe(prefix),
    }.items():
        try:
            checks[label] = {'status': 'PASS', **probe()}
        except Exception as error:
            checks[label] = {'status': 'FAIL', 'reason': type(error).__name__, 'detail': str(error)}
    report['success'] = all(row['status'] != 'FAIL' for row in checks.values())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, default=sys.prefix)
    parser.add_argument('--torch', action='store_true', help='Verify the optional PyTorch installation')
    parser.add_argument('--output', type=Path, help='Write a local JSON report; external paths may be included')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='science-python-acceptance-') as name:
        report = acceptance(args.prefix, Path(name), torch=args.torch)
    text = json.dumps(report, indent=2) + '\n'
    if args.output:
        args.output.write_text(text, encoding='utf-8')
    else:
        print(text, end='')
    return 0 if report['success'] else 1


if __name__ == '__main__':
    sys.exit(main())
