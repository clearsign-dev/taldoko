"""One unsigned packaging rehearsal, in a disposable hosted Windows job only.

No signing credentials or signer. Test a refusing NSIS finalizer, then an
identity pass-through. The original files remain in candidate/. Never upload
the temporary packages. All inputs are public fixtures or unsigned app bytes.
"""

from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time


def need(ok, message):
    if not ok:
        raise SystemExit(message)


def digest(path):
    need(path.is_file() and path.stat().st_nlink == 1 and not path.is_symlink(), path.name)
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def check(path, pin):
    need(digest(path) == pin, f"unexpected bytes in {path.name}")


def local(path):
    value = str(path)
    need(re.fullmatch(r"[A-Za-z]:\\[A-Za-z0-9_ .\\-]+", value)
         and path.is_absolute() and ".." not in path.parts, "expected a simple local path")
    return path


def run(*cmd, cwd=None, env=None, seconds=150, allow_error=False):
    child = subprocess.run(list(map(str, cmd)), cwd=cwd, env=env, timeout=seconds,
                           stdin=subprocess.DEVNULL, capture_output=True)
    if child.returncode and not allow_error:
        print(child.stderr.decode(errors="replace")[-1150:], file=sys.stderr)
        raise SystemExit(f"{Path(cmd[0]).name} returned {child.returncode}")
    return child


def callback(mode, name):
    # A real production signer is outside the scope of this test.
    temp = local(Path(os.environ["TEMP"])).resolve(strict=True)
    path = local(Path(name))
    need(temp == scratch / mode and path.resolve(strict=True).parent == temp,
         "unexpected finalizer path")
    pin = digest(path)
    with path.open("rb") as stream:
        need(stream.read(2) == b"MZ", "expected Windows executable")
    with (scratch / (mode + ".bin")).open("xb") as saved:
        saved.write(path.read_bytes())
    check(scratch / (mode + ".bin"), pin)
    check(path, pin)
    if mode == "refuse":
        raise SystemExit(37)
    # Preserve the file verbatim so its checksum and uninstall still work.
    need(mode == "observe", "unexpected mode")


def compile_bundle(mode):
    need(not bundle.exists() or not list(bundle.rglob("*.exe")), "unexpected installer")
    temp = scratch / mode
    temp.mkdir()
    env = {**os.environ, "TEMP": str(temp), "TMP": str(temp)}
    # The hook is a disposable copy. Retain every migration check.
    need(Path(sys.executable).name.lower() == "python.exe", "expected the checked Python interpreter")
    env["PATH"] = str(local(Path(sys.executable)).parent) + os.pathsep + env["PATH"]
    directive = ('!uninstfinalize \'python.exe -ISB "' + str(local(Path(__file__).resolve())) +
                 '" ' + mode + ' "%1"\' = 0\n')
    extra = scratch / (mode + ".nsh")
    extra.write_bytes(original + b"\n" + directive.encode("ascii"))
    overlay = scratch / (mode + ".json")
    override = {"installerHooks": str(extra)}
    overlay.write_text(json.dumps({"bundle": {"windows": {"nsis": override}}}), encoding="ascii")
    args = (node, cli, "bundle", "--bundles", "nsis" if mode == "refuse" else "msi,nsis",
            "--no-binary-patching", "--no-sign", "--config", overlay)
    r = run(*args, cwd=desktop, env=env, seconds=240, allow_error=True)
    check(app, app_pin)
    if not (scratch / (mode + ".bin")).is_file() or (r.returncode != 0) != (mode == "refuse"):
        print((r.stdout + r.stderr).decode(errors="replace")[-1800:], file=sys.stderr)
        raise SystemExit("compiler did not honor the requested finalizer")
    if mode == "refuse":
        need(not setup.exists() and not msi.exists(), "compiler released a refused package")
        print("The compiler refused the test build before emitting a package.", flush=True)


def rejection(setup_pin, uninstaller, uninstall_pin):
    verifier = source / "scripts/signing-handoff/verify_uninstaller.py"
    result = run(sys.executable, "-ISB", verifier, "--setup", setup,
                 "--uninstaller", uninstaller, "--setup-sha256", setup_pin,
                 "--uninstaller-sha256", uninstall_pin,
                 "--windows-thumbprint", "0" * 40, allow_error=True)
    need(result.returncode == 1 and not result.stdout and b"WinVerifyTrust failed" in result.stderr,
         "expected unsigned setup to be refused by Windows")
    # The paired verifier must stop on setup. Check the other files individually too.
    sys.path.insert(0, str(verifier.parent))
    try:
        import verify_return
    finally:
        sys.path.pop(0)
    for path in (app, msi, setup, uninstaller):
        try:
            verify_return.authenticode_thumbprint(path)
        except ValueError as exc:
            need("WinVerifyTrust failed" in str(exc), "unexpected Windows refusal")
        else:
            raise SystemExit("unexpected Windows trust")


def clean(home):
    import winreg
    for root in (os.environ["APPDATA"] + r"\Microsoft\Windows\Start Menu\Programs",
                 Path.home() / "Desktop"):
        if list(Path(root).rglob("Taldoko.lnk")):
            return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Taldoko"):
            return False
    except FileNotFoundError:
        return not ((home / app.name).exists() or (home / "uninstall.exe").exists())


def exercise():
    # Check both original packages before extracting the app. Never run a download.
    files = root / "candidate"
    check(files / setup.name, os.environ["INPUT_SETUP"])
    check(files / msi.name, os.environ["INPUT_MSI"])
    scratch.mkdir()
    seven = Path(os.environ["ProgramFiles"]) / "7-Zip/7z.exe"
    from_msi = run(seven, "e", "-so", "-bd", "-bb0", files / msi.name, "Path").stdout
    from_setup = run(seven, "e", "-so", "-bd", "-bb0", files / setup.name, app.name).stdout
    need(from_msi == from_setup and from_setup.startswith(b"MZ"), "different programs")
    with (scratch / "original.bin").open("xb") as output:
        output.write(from_msi)
    check(scratch / "original.bin", app_pin)
    app.parent.mkdir(parents=True)
    shutil.copyfile(scratch / "original.bin", app)
    check(app, app_pin)
    need(json.loads((desktop / "package.json").read_bytes())["scripts"]["bundle:windows"]
         == "tauri bundle --bundles msi,nsis --no-binary-patching --no-sign", "bundle recipe")
    need(json.loads((cli.parent / "package.json").read_bytes())["version"] == "2.12.0",
         "unexpected Tauri version")
    need(original.replace(b"\r\n", b"\n") == run("git", "show",
         "HEAD:desktop/src-tauri/installer-hooks.nsh", cwd=source).stdout, "wrong hooks")
    need(b"!uninstfinalize" not in original, "pre-existing finalizer")
    compile_bundle("refuse")
    compile_bundle("observe")
    need(hooks.read_bytes() == original, "migration checks changed")
    check(app, app_pin)
    check(scratch / "original.bin", app_pin)
    msi_pin, setup_pin, uninstall_pin = map(digest, (msi, setup, scratch / "observe.bin"))
    need(len({msi_pin, setup_pin, uninstall_pin, app_pin}) == 4, "reused file")
    # Use a private test destination and remove each install before the next.
    msi_home = scratch / "test-msi"
    nsis_home = scratch / "test-setup"
    msiexec = Path(os.environ["SystemRoot"]) / "System32/msiexec.exe"
    check(msi, msi_pin)
    run(msiexec, "/i", msi, "/qn", "/norestart", "INSTALLDIR=" + str(msi_home))
    check(msi_home / app.name, app_pin)
    run(msiexec, "/x", msi, "/qn", "/norestart")
    need(not (msi_home / app.name).exists(), "MSI app still installed")
    check(setup, setup_pin)
    need(" " not in str(nsis_home), "silent setup requires a simple directory")
    need(clean(nsis_home), "unexpected existing setup, registration or shortcuts")
    run(setup, "/S", "/D=" + str(nsis_home))
    check(nsis_home / app.name, app_pin)
    uninstall = nsis_home / "uninstall.exe"
    check(uninstall, uninstall_pin)
    need(uninstall.read_bytes() == (scratch / "observe.bin").read_bytes(), "uninstaller changed")
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Taldoko") as key:
        need(winreg.QueryValueEx(key, "MainBinaryName")[0] == app.name, "registration mismatch")
    for folder in (Path.home() / "Desktop",
                   Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs"):
        need(len(list(folder.rglob("Taldoko.lnk"))) == 1, "missing or duplicate shortcut")
    rejection(setup_pin, uninstall, uninstall_pin)
    check(uninstall, uninstall_pin)
    run(uninstall, "/S")
    # Silent NSIS uninstall starts a temporary child and the parent may exit first.
    deadline = time.monotonic() + 90
    while not clean(nsis_home):
        need(time.monotonic() < deadline, "setup files, registration or shortcuts still present")
        time.sleep(0.4)
    for path, pin in ((msi, msi_pin), (setup, setup_pin), (app, app_pin),
                      (files / setup.name, os.environ["INPUT_SETUP"]),
                      (files / msi.name, os.environ["INPUT_MSI"])):
        check(path, pin)
    print("TALDOKO_QA " + json.dumps(dict(
        commit=os.environ["PRODUCT_SHA"], app=app_pin, msi=msi_pin, setup=setup_pin,
        uninstaller=uninstall_pin, inputMsi=os.environ["INPUT_MSI"],
        inputSetup=os.environ["INPUT_SETUP"], refused=True, passThrough=True,
        appsMatched=True, uninstallMatched=True, msiRemoved=True, nsisRemoved=True,
        nativeTrustRefusals=4, signed=False, releaseAuthorized=False), sort_keys=True))


if __name__ == "__main__":
    need(sys.platform == "win32" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
         and os.environ.get("GITHUB_REPOSITORY") == "clearsign-dev/taldoko"
         and os.environ.get("GITHUB_REF") == "refs/heads/codex/verify-desktop-migration"
         and os.environ.get("GITHUB_EVENT_NAME") == "push", "hosted QA branch only")
    scratch = local(Path(os.environ["RUNNER_TEMP"]).resolve()) / "repack-qa"
    if len(sys.argv) == 3 and sys.argv[1] in ("refuse", "observe"):
        callback(*sys.argv[1:])
    else:
        need(len(sys.argv) == 1, "unexpected arguments")
        root = local(Path.cwd())
        source = root / "reviewed"
        need(run("git", "rev-parse", "HEAD", cwd=source).stdout.decode().strip()
             == os.environ["PRODUCT_SHA"], "wrong product checkout")
        node = shutil.which("node.exe")
        desktop = source / "desktop"
        cli = desktop / "node_modules/@tauri-apps/cli/tauri.js"
        app = desktop / "src-tauri/target/release/clearsign-desktop.exe"
        app_pin = os.environ["INPUT_APP"]
        hooks = desktop / "src-tauri/installer-hooks.nsh"
        original = hooks.read_bytes()
        bundle = app.parent / "bundle"
        msi = bundle / "msi/Taldoko_0.1.8_x64_en-US.msi"
        setup = bundle / "nsis/Taldoko_0.1.8_x64-setup.exe"
        exercise()
