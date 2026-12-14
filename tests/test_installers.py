from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class TestCrossPlatformInstallers(unittest.TestCase):
    """Verify one-command macOS/Linux and Windows installer scripts."""

    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parent.parent

    def test_installer_scripts_present_and_use_no_git_archive_url(self) -> None:
        expected_url = "https://github.com/SravanKandregula/Zssfalcon/archive/refs/heads/main.zip"
        for name in ("install.sh", "install.bat", "install.ps1"):
            script = self.root / name
            self.assertTrue(script.is_file(), f"Missing {name}")
            text = script.read_text(encoding="utf-8")
            self.assertIn(expected_url, text)
            self.assertNotIn("git+", text)

        bat_text = (self.root / "install.bat").read_text(encoding="utf-8")
        self.assertIn("%USERPROFILE%\\.zssfalcon-venv", bat_text)
        self.assertIn("$null -eq $p", bat_text)

        ps_text = (self.root / "install.ps1").read_text(encoding="utf-8")
        self.assertIn(".zssfalcon-venv", ps_text)
        self.assertIn("[Environment]::SetEnvironmentVariable", ps_text)

    def test_install_sh_syntax_and_idempotent_rc_path_handling(self) -> None:
        sh_path = self.root / "install.sh"
        syntax = subprocess.run(
            ["bash", "-n", str(sh_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        # Verify install.sh cleanly creates symlink & updates temporary shell rc without duplicating lines
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            fake_home = tmp_path / "home"
            fake_home.mkdir()
            zshrc = fake_home / ".zshrc"
            zshrc.write_text("# existing config\n", encoding="utf-8")

            # Use a tiny fake zssfalcon CLI binary inside a fake pre-built venv
            venv_dir = tmp_path / "venv"
            (venv_dir / "bin").mkdir(parents=True)
            fake_py = venv_dir / "bin" / "python"
            fake_py.write_text(
                "#!/usr/bin/env bash\nexit 0\n",
                encoding="utf-8",
            )
            fake_py.chmod(0o755)
            fake_cli = venv_dir / "bin" / "zssfalcon"
            fake_cli.write_text(
                "#!/usr/bin/env bash\necho 'Zssfalcon 1.0.0'\n",
                encoding="utf-8",
            )
            fake_cli.chmod(0o755)

            bin_dir = tmp_path / "bin"
            env = dict(os.environ)
            env["HOME"] = str(fake_home)
            env["ZSSFALCON_VENV_DIR"] = str(venv_dir)
            env["ZSSFALCON_BIN_DIR"] = str(bin_dir)
            env["ZSSFALCON_PACKAGE_URL"] = "mock"
            env["PATH"] = "/usr/bin:/bin"

            for _ in range(2):
                res = subprocess.run(
                    ["bash", str(sh_path)],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

            self.assertTrue((bin_dir / "zssfalcon").is_symlink())
            rc_lines = zshrc.read_text(encoding="utf-8")
            self.assertEqual(rc_lines.count(".local/bin"), 1)


if __name__ == "__main__":
    unittest.main()
