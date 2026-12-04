import dataclasses
from datetime import timezone
import importlib
from pathlib import Path, PurePosixPath
import sys
from types import SimpleNamespace
from unittest import mock

import pytest

import fixtures
import fixtures.BSODdet as MUT


# Capture the real import-time object before `TestBoundaries` replaces it.
SOURCE_DEFAULT_CONFIG = MUT._DEF__FXT_CFG
runID = '20261201T020304Z--01234567'
watchScr = '/synthetic/bsodDet/src/scripts/host/watch-crash.sh'


class PathMocks:
    '''Create lexical path values whose filesystem operations are mocks.'''

    def __init__(self) -> None:
        self.values = {}
        self.factory = mock.Mock(side_effect=self.Make)

    def Make(self, value: object) -> mock.MagicMock:
        pathValue = PurePosixPath(str(value))
        if (pathValue in self.values): return self.values[pathValue]
        path = mock.MagicMock(name=f'Path({pathValue})')
        self.values[pathValue] = path
        path.__str__.return_value = str(pathValue)
        path.read_text.side_effect = FileNotFoundError(str(pathValue))
        path.absolute.return_value = path
        path.resolve.return_value = path
        path.__truediv__.side_effect = lambda child: self.Make(
            (pathValue / PurePosixPath(str(child)))
        )
        return path

    def ResolveAs(self, source: object, resolved: object) -> None:
        self.Make(source).resolve.return_value = self.Make(resolved)


class FormattedTime:
    '''Forward the format request to a canned result without formatting.'''

    def __init__(self, formatter: mock.Mock) -> None:
        self.formatter = formatter

    def __format__(self, formatSpec: str) -> str:
        return self.formatter(formatSpec)


def MakeNamedDict(*args: object, **kwargs: object) -> SimpleNamespace:
    '''Make a shallow namespace token; do not merge or recurse.'''
    if args: return SimpleNamespace(payload=args[0])
    return SimpleNamespace(**kwargs)


def LoadDefaultConfig(paths: PathMocks, getenv: mock.Mock) -> SimpleNamespace:
    '''Import a fresh fixture module with isolated default config bindings.'''
    shared = mock.MagicMock(name='LPQE__DEF__FXT_CFG')
    shared.__or__.side_effect = lambda other: other
    with mock.patch.dict(sys.modules, {
        'os': SimpleNamespace(getenv=getenv),
        'pathlib': SimpleNamespace(Path=paths.factory),
        'fixtures.libs.CommonModel': SimpleNamespace(
            LPQE__DEF__FXT_CFG=shared,
        ),
        'libs.CustomTypes': SimpleNamespace(NamedDict=MakeNamedDict),
    }):
        sys.modules.pop(MUT.__name__)
        with mock.patch.object(fixtures, 'BSODdet'):
            return importlib.import_module(MUT.__name__)._DEF__FXT_CFG


@pytest.fixture(autouse=True, name='testBoundaries')
def TestBoundaries(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    paths = PathMocks()
    environ = {'PATH': '/synthetic/bin', 'HOME': '/synthetic/home'}
    formatNow = mock.Mock(return_value='20261201T020304Z')
    clock = mock.Mock()
    clock.now.return_value = FormattedTime(formatNow)
    uuid = mock.Mock(
        return_value=SimpleNamespace(hex='0123456789abcdef0123456789abcdef'),
    )
    summary = {'ok': False, 'runId': runID}
    loads = mock.Mock(return_value=summary)
    cmdRes = SimpleNamespace(exitStat=7, success=False)
    commandRun = mock.Mock(return_value=cmdRes)
    commandFactory = mock.Mock(return_value=SimpleNamespace(Run=commandRun))
    namedDict = mock.Mock(side_effect=MakeNamedDict)
    logs = mock.Mock()
    defaults = mock.MagicMock()
    monkeypatch.setattr(MUT, 'Path', paths.factory)
    monkeypatch.setattr(MUT, 'os', SimpleNamespace(environ=environ))
    monkeypatch.setattr(MUT, 'datetime', clock)
    monkeypatch.setattr(MUT, 'uuid4', uuid)
    monkeypatch.setattr(MUT, 'json', SimpleNamespace(loads=loads))
    monkeypatch.setattr(MUT, 'CmdExec', commandFactory)
    monkeypatch.setattr(MUT, 'NamedDict', namedDict)
    monkeypatch.setattr(MUT, 'logs', logs)
    monkeypatch.setattr(MUT, '_DEF__FXT_CFG', defaults)
    return SimpleNamespace(
        paths=paths, environ=environ, formatNow=formatNow, clock=clock,
        uuid=uuid, summary=summary, loads=loads, cmdRes=cmdRes,
        commandRun=commandRun, commandFactory=commandFactory,
        namedDict=namedDict, logs=logs, defaults=defaults,
    )


@pytest.fixture(name='watchContext')
def WatchContext(testBoundaries: SimpleNamespace) -> SimpleNamespace:
    paths = testBoundaries.paths
    paths.ResolveAs('/synthetic/bsodDet-raw', '/synthetic/bsodDet')
    # The watcher and `outDir` both use the resolved `artRoot`.
    paths.ResolveAs('/synthetic/evidence-raw', '/synthetic/evidence')
    outDir = paths.Make('/synthetic/evidence') / runID
    summaryFile = outDir / 'evidence-summary.json'
    summaryFile.read_text.side_effect = None
    summaryFile.read_text.return_value = 'canned-summary-text'
    detCfg = SimpleNamespace(
        artRoot='/synthetic/evidence-raw',
        watchOpts=[],
        bsodDetEnv={},
    )
    runConfig = SimpleNamespace(
        kCfg='/synthetic/kubeconfig',
        ns='synthetic-ns',
        fxtInf=SimpleNamespace(
            rootPath=SimpleNamespace(bsodDet='/synthetic/bsodDet-raw'),
            bsodDetCfg=detCfg,
        ),
    )
    config = mock.MagicMock()
    config.__or__.return_value = runConfig
    bsodDet = MUT.BSODdet(
        mock.sentinel.request,
        MUT.InstParsBSODdet(fxtCfgObj=config),
    )
    return SimpleNamespace(
        boundary=testBoundaries, outDir=outDir, summaryFile=summaryFile,
        detCfg=detCfg, runConfig=runConfig, config=config, bsodDet=bsodDet,
    )


def ExpectedCommand(
    *watchOpts: str,
    artRoot: str = '/synthetic/evidence',
) -> list[str]:
    return [
        watchScr,
        '--ns', 'synthetic-ns',
        '--vm', 'vm-one',
        '--out', artRoot,
        '--evidence-mount', artRoot,
        '--run-id', runID,
        *watchOpts,
    ]


def test__DEF__FXT_CFG_DefaultsToNoExtraWatcherOptionsOrEnvironment() -> None:
    detCfg = SOURCE_DEFAULT_CONFIG.fxtInf.bsodDetCfg
    assert (detCfg.watchOpts == [])
    assert (detCfg.bsodDetEnv == {})
    assert isinstance(detCfg.artRoot, Path)
    assert detCfg.artRoot.is_absolute()
    assert isinstance(SOURCE_DEFAULT_CONFIG.fxtInf.rootPath.bsodDet, Path)


@pytest.mark.parametrize(('environ', 'rawRoot'), [
    pytest.param({}, '/tmp/persistent-bsod-evidence', id='default'),
    pytest.param(
        {'BSOD_DET__EVIDENCE__MOUNT': 'relative/art'},
        'relative/art',
        id='environment',
    ),
])
def test__DEF__FXT_CFG_ResolvesArtRootAtImport(
    testBoundaries: SimpleNamespace,
    environ: dict[str, str],
    rawRoot: str,
) -> None:
    paths = testBoundaries.paths
    paths.ResolveAs(rawRoot, '/synthetic/resolved-art')
    getenv = mock.Mock(
        side_effect=lambda name, default: environ.get(name, default),
    )
    detCfg = LoadDefaultConfig(paths, getenv).fxtInf.bsodDetCfg
    assert (getenv.call_count == 2)
    assert (getenv.call_args_list[1] == mock.call(
        'BSOD_DET__EVIDENCE__MOUNT', '/tmp/persistent-bsod-evidence',
    ))
    paths.Make(rawRoot).resolve.assert_called_once_with()
    assert (detCfg.artRoot is paths.Make('/synthetic/resolved-art'))
    assert (sys.modules[MUT.__name__] is MUT)
    assert (fixtures.BSODdet is MUT)


def test__BD__VALID__WATCH_OPTS_ListsManagedAndIntentionalOptions() -> None:
    assert (MUT._BD__VALID__WATCH_OPTS == (
        '--ns', '--vm', '--out', '--evidence-mount', '--run-id', '--metadata',
        '--intentional',
    ))


def test_Init_StoresRequestAndInstanceParameters() -> None:
    iPars = MUT.InstParsBSODdet(fxtCfgObj=mock.sentinel.fxtCfgObj)
    bsodDet = MUT.BSODdet(mock.sentinel.request, iPars)
    assert (bsodDet.request is mock.sentinel.request)
    assert (bsodDet.iPars is iPars)
    with pytest.raises(dataclasses.FrozenInstanceError):
        iPars.fxtCfgObj = object()


def test_Watch_RunsWatcherThenReturnsRunSummary(
    watchContext: SimpleNamespace,
) -> None:
    context = watchContext
    boundary = context.boundary

    def ReadSummary(**kwargs: object) -> str:
        # The summary is read only after the watcher exits.
        boundary.commandRun.assert_called_once()
        return 'canned-summary-text'

    context.summaryFile.read_text.side_effect = ReadSummary
    result = context.bsodDet.Watch('vm-one')
    assert (boundary.namedDict.call_args_list[0] == mock.call({}))
    context.config.__or__.assert_called_once_with(SimpleNamespace(payload={}))
    boundary.clock.now.assert_called_once_with(timezone.utc)
    boundary.formatNow.assert_called_once_with('%Y%m%dT%H%M%SZ')
    boundary.uuid.assert_called_once_with()
    boundary.commandFactory.assert_called_once_with()
    boundary.commandRun.assert_called_once_with(
        ExpectedCommand(),
        warnOnFail=False,
        spPars={'env': {
            'PATH': '/synthetic/bin',
            'HOME': '/synthetic/home',
            'KUBECONFIG': '/synthetic/kubeconfig',
            'BSOD_DET__NS': 'synthetic-ns',
        }},
    )
    boundary.logs.info.assert_called_once_with(
        'The BSOD Detector watcher exited (7), see '
        f'`/synthetic/evidence/{runID}`.'
    )
    context.summaryFile.read_text.assert_called_once_with(encoding='utf-8')
    boundary.loads.assert_called_once_with('canned-summary-text')
    assert (boundary.namedDict.call_args_list[-1] == mock.call(
        result=boundary.cmdRes,
        runID=runID,
        outDir=context.outDir,
        summary=boundary.summary,
    ))
    assert (result.result is boundary.cmdRes)
    assert (result.runID == runID)
    assert (result.outDir is context.outDir)
    assert (result.summary is boundary.summary)


def test_Watch_AppendsWatchOptsAndKeepsFixtureKubeconfigLast(
    watchContext: SimpleNamespace,
) -> None:
    context = watchContext
    boundary = context.boundary
    context.detCfg.watchOpts = ['--no-restart', '--interval', '10']
    context.detCfg.bsodDetEnv = {
        'BSOD_DET__ARMED__TIMEOUT': '900',
        'PATH': '/override/bin',
        'KUBECONFIG': '/ignored/kubeconfig',
    }
    context.bsodDet.Watch('vm-one', ns='call-ns')
    context.config.__or__.assert_called_once_with(
        SimpleNamespace(payload={'ns': 'call-ns'}),
    )
    boundary.commandRun.assert_called_once_with(
        ExpectedCommand('--no-restart', '--interval', '10'),
        warnOnFail=False,
        spPars={'env': {
            'PATH': '/override/bin',
            'HOME': '/synthetic/home',
            'BSOD_DET__ARMED__TIMEOUT': '900',
            'KUBECONFIG': '/synthetic/kubeconfig',
            'BSOD_DET__NS': 'synthetic-ns',
        }},
    )
    assert (boundary.environ == {
        'PATH': '/synthetic/bin', 'HOME': '/synthetic/home',
    })


def test_Watch_ResolvesOverriddenArtRootForWatcherAndOutDir(
    watchContext: SimpleNamespace,
) -> None:
    context = watchContext
    boundary = context.boundary
    paths = boundary.paths
    # The merged per-call `artRoot` (a rel. path) replaces the default one.
    context.detCfg.artRoot = 'relative/override'
    paths.ResolveAs('relative/override', '/synthetic/cwd/override')
    outDir = paths.Make('/synthetic/cwd/override') / runID
    summaryFile = outDir / 'evidence-summary.json'
    summaryFile.read_text.side_effect = None
    summaryFile.read_text.return_value = 'canned-summary-text'
    result = context.bsodDet.Watch('vm-one', fxtInf=mock.sentinel.fxtInf)
    context.config.__or__.assert_called_once_with(
        SimpleNamespace(payload={'fxtInf': mock.sentinel.fxtInf}),
    )
    paths.Make('relative/override').resolve.assert_called_once_with()
    boundary.commandRun.assert_called_once_with(
        ExpectedCommand(artRoot='/synthetic/cwd/override'),
        warnOnFail=False,
        spPars={'env': {
            'PATH': '/synthetic/bin',
            'HOME': '/synthetic/home',
            'KUBECONFIG': '/synthetic/kubeconfig',
            'BSOD_DET__NS': 'synthetic-ns',
        }},
    )
    boundary.logs.info.assert_called_once_with(
        'The BSOD Detector watcher exited (7), see '
        f'`/synthetic/cwd/override/{runID}`.'
    )
    summaryFile.read_text.assert_called_once_with(encoding='utf-8')
    context.summaryFile.read_text.assert_not_called()
    assert (result.outDir is outDir)
    assert (result.summary is boundary.summary)


def test_Watch_ReturnsNoSummaryWhenWatcherWroteNone(
    watchContext: SimpleNamespace,
) -> None:
    context = watchContext
    context.summaryFile.read_text.side_effect = FileNotFoundError('absent')
    result = context.bsodDet.Watch('vm-one')
    context.boundary.commandRun.assert_called_once()
    context.boundary.loads.assert_not_called()
    assert (result.result is context.boundary.cmdRes)
    assert (result.outDir is context.outDir)
    assert (result.summary is None)


@pytest.mark.parametrize('error', [
    PermissionError('synthetic read failure'),
    ValueError('synthetic parse failure'),
])
def test_Watch_PropagatesOtherSummaryErrors(
    watchContext: SimpleNamespace,
    error: Exception,
) -> None:
    context = watchContext
    if isinstance(error, PermissionError):
        context.summaryFile.read_text.side_effect = error
    else: context.boundary.loads.side_effect = error
    with pytest.raises(type(error)) as raised:
        context.bsodDet.Watch('vm-one')
    assert (raised.value is error)
    context.boundary.commandRun.assert_called_once()


@pytest.mark.parametrize(('watchOpts', 'listed'), [
    (['--ns', 'other'], '--ns'),
    (['--vm', 'other'], '--vm'),
    (['--out', '/other'], '--out'),
    (['--evidence-mount', '/other'], '--evidence-mount'),
    (['--run-id', 'other'], '--run-id'),
    (['--metadata', '/other.json'], '--metadata'),
    (['--intentional'], '--intentional'),
    (
        ['--no-restart', '--run-id', 'other', '--intentional'],
        '--intentional, --run-id',
    ),
])
def test_Watch_RejectsFixtureManagedOrIntentionalOptions(
    watchContext: SimpleNamespace,
    watchOpts: list[str],
    listed: str,
) -> None:
    context = watchContext
    context.detCfg.watchOpts = watchOpts
    with pytest.raises(ValueError) as raised:
        context.bsodDet.Watch('vm-one')
    assert (str(raised.value) == (
        f'The `watchOpts` must not contain: {listed}.'
    ))
    context.boundary.clock.now.assert_not_called()
    context.boundary.commandFactory.assert_not_called()
    context.boundary.logs.info.assert_not_called()
    context.summaryFile.read_text.assert_not_called()


@pytest.mark.parametrize('field', ['ns', 'fxtInf', 'testPars', 'bsodDet'])
def test_FxtBSODdet_YieldsFrozenObjectThenLogsTeardown(
    testBoundaries: SimpleNamespace,
    field: str,
) -> None:
    boundary = testBoundaries
    fxtInf = SimpleNamespace(bsodDetCfg=SimpleNamespace(watchOpts=[]))
    testPars = SimpleNamespace(vmName='vm-one')
    final = SimpleNamespace(ns='custom-ns', fxtInf=fxtInf, testPars=testPars)
    boundary.defaults.__or__.return_value = final
    request = SimpleNamespace(param={'ns': 'custom-ns', 'testPars': testPars})
    generator = MUT.FxtBSODdet.__wrapped__(request)
    context = next(generator)
    boundary.namedDict.assert_called_once_with(
        ns='custom-ns', testPars=testPars,
    )
    boundary.defaults.__or__.assert_called_once_with(
        SimpleNamespace(ns='custom-ns', testPars=testPars),
    )
    assert isinstance(context, MUT.FxtObjBSODdet)
    assert (
        [item.name for item in dataclasses.fields(context)] ==
        ['ns', 'fxtInf', 'testPars', 'bsodDet']
    )
    assert (context.ns == 'custom-ns')
    assert (context.fxtInf is fxtInf)
    assert (context.testPars is testPars)
    assert isinstance(context.bsodDet, MUT.BSODdet)
    assert (context.bsodDet.request is request)
    assert (context.bsodDet.iPars.fxtCfgObj is final)
    original = getattr(context, field)
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(context, field, object())
    assert (getattr(context, field) is original)
    boundary.logs.info.assert_not_called()
    with pytest.raises(StopIteration):
        next(generator)
    boundary.logs.info.assert_called_once_with(
        'The `fxtBSODdet` fixture teardown complete.',
    )
    boundary.commandFactory.assert_not_called()


def test_FxtBSODdet_UsesDefaultsWithoutParametrization(
    testBoundaries: SimpleNamespace,
) -> None:
    boundary = testBoundaries
    final = SimpleNamespace(
        ns='default', fxtInf=SimpleNamespace(), testPars=SimpleNamespace(),
    )
    boundary.defaults.__or__.return_value = final
    request = SimpleNamespace()
    generator = MUT.FxtBSODdet.__wrapped__(request)
    context = next(generator)
    boundary.namedDict.assert_called_once_with()
    boundary.defaults.__or__.assert_called_once_with(SimpleNamespace())
    assert (context.bsodDet.iPars.fxtCfgObj is final)
    generator.close()
