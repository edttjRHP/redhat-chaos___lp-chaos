# BSOD Detector Fixture

Use `fxtBSODdet` to detect a suspected Windows Blue Screen of Death (BSOD) on a VM of the Cluster Under Test (CUT) and collect its evidence through the BSOD
Detector watcher (`watch-crash.sh`). The fixture is diagnostic only: it does not inject crashes, and the setup does not install the detector's crash injector.
The installed watcher helper `guest-agent.py` also has an `exec-crash` sub-command, which the fixture never calls. The fixture does not provision or prepare
the VM, nor undo the changes made by the watcher.


## Prerequisites

  - The fixture uses the BSOD Detector at `fxtInf.rootPath.bsodDet` (default: `vendor/bsodDet` under the PyTest root). `setup.sh` installs it: it runs
    `setup--fxt--BSODdet.sh`, which extracts only the
    [`apps/bsod-detector`](https://github.com/redhat-chai-bot/RedHatQE_OpenShift-LP-QE--Tools/tree/feat/add-bsod-detector/apps/bsod-detector) sub-tree,
    without `src/scripts/crash-injector/`, of the public `feat/add-bsod-detector` branch archive into
    `IENG_PYTEST____FXT__BSODDET____DEF_FXT_CFG__ROOTPATH_BSODDET` (relative paths resolve from the PyTest root). The setup verifies the extraction in a
    temporary directory before renaming it into place, so a failed setup leaves no partial installation. It keeps an existing directory, or replaces it with
    mode `1` only after the new one is verified. It installs no dependencies.
  - The watcher and its preflight run on the test runner host. Among others, they need `oc`, `virtctl` (with `memory-dump` and `vmexport`), `jq`, `setsid`,
    `findmnt`, and `python3` able to import `Evtx` (python-evtx) and `volatility3`. `setup.sh` does not check or install them.
  - Among others, the preflight requires a Windows VM with the QEMU guest agent, `runStrategy: Manual` and a block-mode guest disk PVC, a VolumeSnapshotClass,
    a digest-pinned recovery image, a dedicated memory-dump PVC and a persistent evidence mount (`fxtInf.bsodDetCfg.artRoot`). See `README.md` and
    `src/scripts/host/README.md` under the install path for the complete requirements.


## Minimal Usage

After preparing the VM and the detector settings:
```python
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time

from fixtures.BSODdet import FxtObjBSODdet
from libs.CustomTypes import NamedDict


def test_WatchDuringWorkload(fxtBSODdet: FxtObjBSODdet, tmp_path: Path) -> None:
    readyFile = tmp_path / 'watcher-ready'  # A new path: not armed yet.
    with ThreadPoolExecutor(max_workers=1) as pool:
        watch = pool.submit(
            fxtBSODdet.bsodDet.Watch,
            'my-windows-vm',
            fxtInf=NamedDict(bsodDetCfg=NamedDict(
                watchOpts=['--ready-file', str(readyFile)],
            )),
        )
        while not (readyFile.exists() or watch.done()): time.sleep(5)
        assert readyFile.exists()  # Armed, rather than ended early.
        RunAuthorizedWorkload()  # Test specific, not provided by the fixture.
        run = watch.result()
    assert (run.summary is not None)  # The watcher wrote its verdict.
```

Assert the outcome your test expects from the returned run (see [Results](#results-side-effects-and-artifacts)). This is a usage example, not a portable
acceptance test. See the complete [Fixture Configuration and Parametrization, and the `Watch` API reference](../fixtures/BSODdet.py).


## Configuration

  - Configure via indirect parametrization with `ns`, `kCfg`, `testPars`, and nested `NamedDict` settings. The `ns` is the Namespace of the watched VM and
    the `kCfg` is passed to the watcher as `KUBECONFIG`. Use absolute paths. The `fxtInf.rootPath.bsodDet` and `fxtInf.bsodDetCfg.artRoot` (artifact root) take
    `pathlib.Path` values: `NamedDict` merges reject a `str` there.
  - The `Watch(vmName, **fxtCfgArgs)` runs `watch-crash.sh --ns <ns> --vm <vmName> --out <artRoot> --evidence-mount <artRoot> --run-id <runID>`
    followed by `fxtInf.bsodDetCfg.watchOpts`, in the inherited environment updated by `fxtInf.bsodDetCfg.bsodDetEnv` and then `KUBECONFIG`. Call overrides
    apply to that call only, and matching lists append. Without `--metadata`, the watcher runs its own preflight first. The `artRoot` is resolved before it is
    passed as both `--out` and `--evidence-mount`.
  - Supply the detector settings as string values through `bsodDetEnv`, e.g. `BSOD_DET__SNAPSHOT__CLASS`, `BSOD_DET__RECOVERY__IMAGE`,
    `BSOD_DET__MEMORY__DUMP_PVC`, `BSOD_DET__EVIDENCE__STORAGE_ID`, `BSOD_EVIDENCE_VOLUME_KIND` and `BSOD_DET__ARMED__TIMEOUT`, or through `watchOpts`, e.g.
    `--snap-class`, `--interval`, `--miss`, `--ready-file` and `--no-restart`. The options set by the fixture, `--metadata` and `--intentional` are rejected.
  - The `Watch` blocks until the watcher exits. To observe a workload, call it from another thread, and start the workload once the watcher is armed: pass
    a new `--ready-file` path per call, as above, and wait until the watcher creates that file or ends. It never removes an existing file.


## Results, Side Effects and Artifacts

The `Watch` returns `result` (the watcher `CmdRes`), `runID` (`YYYYMMDDTHHmmssZ--<hex>`), `outDir` (the resolved `<artRoot>/<runID>`) and `summary`
(the parsed `evidence-summary.json`, or `None` if the watcher did not write it, e.g. on an early preflight failure). A non-zero exit status alone does not
mean a crash: the watcher also writes a summary and exits non-zero, with a `detection` stage error, when its armed observation phase
(`BSOD_DET__ARMED__TIMEOUT`, default: 3600 seconds) ends without a corroborated crash. Inspect `summary` (`ok`, `stageErrors`,
`missingRequiredArtifactTypes`, `invalidArtifacts`) and `outDir` (`watcher.log`, `stage-errors.jsonl`) before asserting.

With the current detector branch, `summary.ok` is not `true` in the natural crash mode the fixture uses, so the watcher exits non-zero even after capturing a
crash: that mode still requires `checksums`, `parse-dump-header.json` and `events.json`, which the detector extractor no longer produces. The detector
`README.md` documents its validation policy and current limitations.

The fixture restores nothing and retains each run directory. The watcher and its preflight change the CUT and the VM. Among others, the preflight can create
the memory-dump and evidence PVCs, runs a temporary probe Pod, applies the guest crash-dump registry settings, and can try to install the QEMU guest agent.
After a detected crash, the watcher captures memory through a VirtualMachineExport, stops the VM, copies guest files through a `virtctl guestfs` Pod and
restarts the VM (unless `--no-restart`). Watch only disposable VMs in an authorized, disposable CUT.


## Best Practices

  - The framework [Best Practices](../README.md#best-practices) apply.
  - Review the detector side effects before watching a VM.
  - Keep crash injection out of this fixture: it is diagnostic only.
