'''
BSOD Detector (BSODdet) Fixture for Windows guest crash detection.

Detect a suspected Windows Blue Screen of Death (BSOD) on a VM of the Cluster
Under Test (CUT) and collect its evidence through the BSOD Detector watcher.

Dependencies:
  - Stand-alone packages:
    - https://github.com/redhat-chai-bot/RedHatQE_OpenShift-LP-QE--Tools/tree/feat/add-bsod-detector/apps/bsod-detector
'''
from collections.abc import Generator
import dataclasses
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from fixtures.libs.CommonModel import LPQE__DEF__FXT_CFG
from libs.CustomTypes import NamedDict
from libs.Utils.CmdExec import CmdExec


logs = logging.getLogger()
_DEF__FXT_CFG = LPQE__DEF__FXT_CFG | NamedDict(
    fxtInf=NamedDict(
        rootPath=NamedDict(
            bsodDet=Path(os.getenv(
                'IENG_PYTEST____FXT__BSODDET____DEF_FXT_CFG__ROOTPATH_BSODDET',
                f'{Path(__file__).resolve().parent.parent}/vendor/bsodDet',
            )).resolve(),
        ),
        bsodDetCfg=NamedDict(
            artRoot=Path(os.getenv(
                'BSOD_DET__EVIDENCE__MOUNT',
                '/tmp/persistent-bsod-evidence',
            )).resolve(),
            watchOpts=[],
            bsodDetEnv={},
        ),
    ),
    testPars=NamedDict(),
)
_BD__VALID__WATCH_OPTS = (
    '--ns', '--vm', '--out', '--evidence-mount', '--run-id', '--metadata',
    '--intentional',
)


@dataclasses.dataclass(frozen=True)
class InstParsBSODdet:
    fxtCfgObj: NamedDict


@dataclasses.dataclass(frozen=True)
class FxtObjBSODdet:
    '''
    Fixture Object.

    Can be sub-classed to add fields. Sub-classes must also be decorated with
    `@dataclass(frozen=True)`.
    '''
    ns: str
    fxtInf: NamedDict
    testPars: NamedDict
    bsodDet: 'BSODdet'


class BSODdet:
    def __init__(self, request: Any, iPars: InstParsBSODdet) -> None:
        '''
        Store Fixture Configuration for subsequent watcher runs.

        :param request:
            PyTest `request` built-in fixture.
            See `FxtBSODdet()` for fixture parametrization details.
        :param iPars:
            Persistent instance parameters.
            - fxtCfgObj:
                    Base fixture configuration. See `FxtBSODdet()` for details.
        '''
        self.request = request
        self.iPars = iPars

    def Watch(self, vmName: str, **fxtCfgArgs: Any) -> NamedDict:
        '''
        Watch a VM for a suspected BSOD and collect its evidence.

        Run the BSOD Detector watcher (`src/scripts/host/watch-crash.sh`) in
        its default (natural crash) mode, and block until it exits:
        ```bash
        watch-crash.sh --ns <ns> --vm <vmName> --out <artRoot> \\
            --evidence-mount <artRoot> --run-id <runID> <watchOpts>...
        ```
        Without `--metadata`, the watcher runs its own preflight first. It
        exits after a corroborated crash has been handled, or after its armed
        observation phase (`BSOD_DET__ARMED__TIMEOUT`, default: 3600 sec.)
        ends without a crash.

        See `docs/guide--BSODdet.md` for prerequisites, side effects and
        artifacts.

        :param vmName:
            Name of the VM to watch, in the Fixture `ns`.
        :param fxtCfgArgs:
            Fixture conf. overrides. See `FxtBSODdet()` for details.

        :return:
            A `NamedDict` where:
              - result:     The watcher `CmdRes` (a non-zero `exitStat` also
                            covers an observation phase without a crash).
              - runID:      The watcher run ID (`YYYYMMDDTHHmmssZ--<hex>`).
              - outDir:     The resolved run evidence dir.
                            (`<artRoot>/<runID>`).
              - summary:    The parsed `evidence-summary.json` of this run, or
                            `None` when the watcher did not write it.

        :raises ValueError:
            The `watchOpts` contain an option listed in
            `_BD__VALID__WATCH_OPTS`.
        '''
        fxtCfg = self.iPars.fxtCfgObj | NamedDict(fxtCfgArgs)
        detCfg = fxtCfg.fxtInf.bsodDetCfg

        bdWatchOpts = sorted(
            set(detCfg.watchOpts).intersection(_BD__VALID__WATCH_OPTS)
        )
        if bdWatchOpts:
            raise ValueError(
                f"The `watchOpts` must not contain: {', '.join(bdWatchOpts)}."
            )

        artRoot = Path(detCfg.artRoot).resolve()
        # The watcher also derives a VirtualMachineExport name from `runID`,
        #   so keep it DNS-label-safe when lower-cased.
        runID = (
            f'{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}--'
            f'{uuid4().hex[:8]}'
        )
        # Match the watcher's output directory for this run.
        outDir = artRoot / runID
        result = CmdExec().Run(
            [
                str(
                    Path(fxtCfg.fxtInf.rootPath.bsodDet).resolve() /
                    'src/scripts/host/watch-crash.sh'
                ),
                '--ns', fxtCfg.ns,
                '--vm', vmName,
                '--out', str(artRoot),
                '--evidence-mount', str(artRoot),
                '--run-id', runID,
                *detCfg.watchOpts,
            ],
            warnOnFail=False,
            spPars={'env': {
                **os.environ,
                **detCfg.bsodDetEnv,
                'KUBECONFIG': str(fxtCfg.kCfg),
                'BSOD_DET__NS': fxtCfg.ns,
            }},
        )
        logs.info(
            f'The BSOD Detector watcher exited ({result.exitStat}), see '
            f'`{outDir}`.'
        )

        try:
            summary = json.loads(
                (outDir / 'evidence-summary.json').read_text(encoding='utf-8')
            )
        except FileNotFoundError:
            summary = None

        return NamedDict(
            result=result,
            runID=runID,
            outDir=outDir,
            summary=summary,
        )


@pytest.fixture(scope='function', name='fxtBSODdet')
def FxtBSODdet(request: Any) -> Generator[FxtObjBSODdet, None, None]:
    '''
    Provide a BSOD Detector watcher runner and parameters to a test.

    This is the complete Fixture Configuration reference (see
    `docs/guide--BSODdet.md` for concise usage).
    Configure via indirect parametrize with `dict` and nested `NamedDict`:
        @pytest.mark.parametrize(
            'fxtBSODdet,',
            [({
                'ns': 'bsod-test',
                'fxtInf': NamedDict(bsodDetCfg=NamedDict(
                    bsodDetEnv={'BSOD_DET__ARMED__TIMEOUT': '900'},
                )),
                'testPars': NamedDict(vmName='bsod-win2025'),
            },)],
            indirect=True,
        )

        Fixture Configuration:
          - kCfg:
            The `KUBECONFIG` file for the watcher (default: `KUBECONFIG` Env.
            Var. value (default: `'~/.kube/config'`)).
          - ns:
            Kubernetes Namespace of the watched VM (default:
            `.libs.CommonConstant.LPQE__DEF__NAMESPACE`).
          - fxtInf:
            Fixture settings:
              - rootPath:
                Root dir. of vendor packages:
                  - bsodDet:
                    A `Path` where the BSOD Detector is installed (default:
                    `IENG_PYTEST____FXT__BSODDET____DEF_FXT_CFG__ROOTPATH_BSODDET`
                    Env. Var. value (default:
                    `'<PyTestRoot>/vendor/bsodDet'`)).
              - bsodDetCfg:
                BSOD Detector configurations:
                  - artRoot:
                    The artifact root: a `Path` of the persistent evidence
                    mount, the parent of each run evidence dir. (default:
                    `BSOD_DET__EVIDENCE__MOUNT` Env. Var. value (default:
                    `'/tmp/persistent-bsod-evidence'`)).
                  - watchOpts:
                    Additional watcher option strings, e.g. `['--no-restart']`
                    (default: `[]`). Options set by the fixture, `--metadata`
                    and `--intentional` are rejected.
                  - bsodDetEnv:
                    Additional Env. Var. (string values) for the watcher, e.g.
                    `BSOD_DET__SNAPSHOT__CLASS` (default: `{}`).
                NOTE:
                  - A rel. path as value of the above Env. Var. will be
                    resolved against CWD during construction of
                    `_DEF__FXT_CFG`.
                  - If overridden (via, i.e. `@pytest.mark.parametrize` or any
                    function call that allow overiding) with rel. path, it will
                    be resolved against CWD at the time it is used.
          - testPars:
            Parameters to be passed to test (default: `NamedDict()`).

    Call `bsodDet.Watch(vmName)` to watch a prepared VM. The fixture restores
    nothing: the watcher and its preflight change the CUT and the VM, and the
    evidence is retained.

    :yield:
        A `FxtObjBSODdet` where:
          - ns:         Kubernetes Namespace.
          - fxtInf:     The resolved fixture settings `NamedDict` (see Fixture
                        Configuration for details).
          - testPars:   A `NamedDict` of test-specific parameters.
          - bsodDet:    A `BSODdet` instance.
    '''
    fxtCfg = _DEF__FXT_CFG | NamedDict(**getattr(request, 'param', {}))

    yield FxtObjBSODdet(
        ns=fxtCfg.ns,
        fxtInf=fxtCfg.fxtInf,
        testPars=fxtCfg.testPars,
        bsodDet=BSODdet(request, InstParsBSODdet(fxtCfgObj=fxtCfg)),
    )

    logs.info('The `fxtBSODdet` fixture teardown complete.')
