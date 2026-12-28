"""Check the installed-disk prompt before the QEMU owner types its recovery value."""
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "storage_qemu"))
import run as storage  # noqa: E402


class InstalledConsoleTests(unittest.TestCase):
    def test_only_the_expected_cryptroot_prompt_can_receive_the_unlock(self):
        class AtPrompt(Exception):
            pass

        vm = Mock()
        vm.prompt.side_effect = AtPrompt
        with self.assertRaises(AtPrompt):
            storage.cold_boot(vm, {}, {}, [])
        vm.type.assert_not_called()
        pattern = vm.prompt.call_args.args[0]
        prompt = "Please unlock disk brain-crypt:"
        progress = "Begin: Mounting root file system ... Begin: Running /scripts/local-top ... "
        for line in (prompt, progress + prompt, "cryptsetup: Enter passphrase for /dev/mapper/brain-crypt:"):
            with self.subTest(line=line):
                self.assertIsNotNone(re.fullmatch(pattern, line, re.IGNORECASE))
        for line in (prompt + " login:", "root@ai-brain:~# echo " + prompt,
                     "Please unlock disk another-volume:", "Please unlock diskbrain-crypt:"):
            with self.subTest(line=line):
                self.assertIsNone(re.fullmatch(pattern, line, re.IGNORECASE))
